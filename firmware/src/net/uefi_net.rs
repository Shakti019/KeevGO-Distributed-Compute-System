use alloc::vec;
use alloc::vec::Vec;
use smoltcp::iface::{Config, Interface, SocketSet};
use smoltcp::phy::{Device, DeviceCapabilities, Medium, RxToken, TxToken};
use smoltcp::socket::dhcpv4;
use smoltcp::socket::tcp;
use smoltcp::time::Instant;
use smoltcp::wire::{EthernetAddress, IpAddress, IpCidr, Ipv4Address};
use uefi::boot::{self, ScopedProtocol};
use uefi::println;
use uefi::proto::network::snp::{ReceiveFlags, SimpleNetwork};

struct SnpRxToken {
    buf: Vec<u8>,
}

impl RxToken for SnpRxToken {
    fn consume<R, F>(self, f: F) -> R
    where
        F: FnOnce(&[u8]) -> R,
    {
        f(&self.buf)
    }
}

struct SnpTxToken<'a> {
    snp: &'a SimpleNetwork,
}

impl<'a> TxToken for SnpTxToken<'a> {
    fn consume<R, F>(self, len: usize, f: F) -> R
    where
        F: FnOnce(&mut [u8]) -> R,
    {
        let mut buf = vec![0u8; len.max(60)];
        let res = f(&mut buf[..len]);
        let _ = self.snp.transmit(0, &buf[..len], None, None, None);
        // Drain recycled TX buffer to keep ring clean
        let _ = self.snp.get_recycled_transmit_buffer_status();
        res
    }
}

struct UefiSnpDevice {
    snp: ScopedProtocol<SimpleNetwork>,
    rx_scratch: Vec<u8>,
}

impl Device for UefiSnpDevice {
    type RxToken<'a> = SnpRxToken where Self: 'a;
    type TxToken<'a> = SnpTxToken<'a> where Self: 'a;

    fn receive(&mut self, _timestamp: Instant) -> Option<(Self::RxToken<'_>, Self::TxToken<'_>)> {
        let mut hdr_sz = 0usize;
        match self.snp.receive(
            &mut self.rx_scratch,
            Some(&mut hdr_sz),
            None,
            None,
            None,
        ) {
            Ok(n) if n > 0 => {
                let pkt = self.rx_scratch[..n].to_vec();
                Some((SnpRxToken { buf: pkt }, SnpTxToken { snp: &self.snp }))
            }
            _ => None,
        }
    }

    fn transmit(&mut self, _timestamp: Instant) -> Option<Self::TxToken<'_>> {
        Some(SnpTxToken { snp: &self.snp })
    }

    fn capabilities(&self) -> DeviceCapabilities {
        let mut caps = DeviceCapabilities::default();
        caps.medium = Medium::Ethernet;
        caps.max_transmission_unit = 1514;
        caps.max_burst_size = Some(4);
        caps
    }
}

/// Universal NIC connect via UEFI SimpleNetwork -> DHCPv4 -> TCP probe to KeevGO VPS (187.55.162.65:80).
pub fn connect_and_probe_vps() {
    let handle = match boot::get_handle_for_protocol::<SimpleNetwork>() {
        Ok(h) => h,
        Err(_) => {
            println!("[NET] No UEFI SimpleNetwork NIC available; continuing in offline compute mode.");
            return;
        }
    };

    let snp = match boot::open_protocol_exclusive::<SimpleNetwork>(handle) {
        Ok(s) => s,
        Err(e) => {
            println!("[NET] Could not open SimpleNetwork exclusively ({:?}); skipping.", e.status());
            return;
        }
    };

    let _ = snp.start();
    let _ = snp.initialize(0, 0);
    let _ = snp.receive_filters(
        ReceiveFlags::UNICAST | ReceiveFlags::BROADCAST,
        ReceiveFlags::empty(),
        false,
        None,
    );
    let _ = snp.get_interrupt_status();

    let mode = snp.mode();
    let mut mac = [0x02, 0x00, 0x00, 0x00, 0x00, 0x01];
    mac.copy_from_slice(&mode.current_address.0[..6]);
    println!(
        "[NET] Universal UEFI NIC Ready | MAC {:02x}:{:02x}:{:02x}:{:02x}:{:02x}:{:02x}",
        mac[0], mac[1], mac[2], mac[3], mac[4], mac[5]
    );

    let mut device = UefiSnpDevice {
        snp,
        rx_scratch: vec![0u8; 2048],
    };

    let hw_addr = EthernetAddress(mac).into();
    let mut iface = Interface::new(Config::new(hw_addr), &mut device, Instant::from_millis(0));
    let mut sockets = SocketSet::new(vec![]);

    let dhcp_handle = sockets.add(dhcpv4::Socket::new());
    let tcp_rx = tcp::SocketBuffer::new(vec![0u8; 4096]);
    let tcp_tx = tcp::SocketBuffer::new(vec![0u8; 2048]);
    let tcp_handle = sockets.add(tcp::Socket::new(tcp_rx, tcp_tx));

    let vps_routes: &[(Ipv4Address, u16)] = &[
        (Ipv4Address::new(187, 55, 162, 65), 80),
        (Ipv4Address::new(187, 55, 162, 65), 8080),
    ];
    let mut route_idx: usize = 0;
    let mut route_ticks: usize = 0;

    let mut ms: i64 = 0;
    let mut got_ip = false;
    let mut tcp_started = false;
    let mut sent_req = false;
    let mut vps_replied = false;

    println!("[NET] Acquiring DHCP IPv4 address...");
    for _ in 0..800 {
        let now = Instant::from_millis(ms);
        iface.poll(now, &mut device, &mut sockets);

        if let Some(dhcpv4::Event::Configured(cfg)) = sockets.get_mut::<dhcpv4::Socket>(dhcp_handle).poll() {
            iface.update_ip_addrs(|addrs| {
                addrs.clear();
                let _ = addrs.push(IpCidr::Ipv4(cfg.address));
            });
            if let Some(router) = cfg.router {
                let _ = iface.routes_mut().add_default_ipv4_route(router);
            }
            got_ip = true;
            println!("[NET] DHCP Acquired IP: {}", cfg.address);
        }

        if got_ip && !tcp_started {
            let (ip4, port) = vps_routes[route_idx % vps_routes.len()];
            let sock = sockets.get_mut::<tcp::Socket>(tcp_handle);
            let vps_ip = IpAddress::Ipv4(ip4);
            if sock.connect(iface.context(), (vps_ip, port), 49152 + route_idx as u16).is_ok() {
                tcp_started = true;
                sent_req = false;
                route_ticks = 0;
                println!("[VPS] Connecting bare-metal TCP (route #{}) -> {}:{}...", route_idx + 1, ip4, port);
            }
        }

        if tcp_started {
            route_ticks += 1;
            let sock = sockets.get_mut::<tcp::Socket>(tcp_handle);
            if sock.may_send() && !sent_req {
                let req = b"GET /health HTTP/1.1\r\nHost: 187.55.162.65\r\nConnection: close\r\n\r\n";
                if sock.send_slice(req).is_ok() {
                    sent_req = true;
                }
            }
            if sock.can_recv() {
                let mut rx = [0u8; 512];
                if let Ok(n) = sock.recv_slice(&mut rx) {
                    if n > 0 {
                        if let Ok(txt) = core::str::from_utf8(&rx[..n]) {
                            println!("[VPS] Live Bare-Metal Response:\n{}", txt.trim());
                        }
                        vps_replied = true;
                        break;
                    }
                }
            } else if route_ticks > 250 && route_idx + 1 < vps_routes.len() {
                // Adaptive route failover if current route stalls > 2.5s
                sock.abort();
                route_idx += 1;
                tcp_started = false;
                println!("[VPS] Route #{} slow/unreachable; adapting to fallback route #{}...", route_idx, route_idx + 1);
            }
        }

        boot::stall(10_000); // 10 ms
        ms += 10;
    }

    if !got_ip {
        println!("[NET] DHCP timeout (no network cable / virtual link).");
    } else if !vps_replied {
        println!("[VPS] TCP probe timed out after 8s.");
    }
}
