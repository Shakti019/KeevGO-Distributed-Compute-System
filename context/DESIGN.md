---
name: KeevGO Distributed Compute Console
colors:
  surface: '#f8f9ff'
  surface-dim: '#cbdbf5'
  surface-bright: '#f8f9ff'
  surface-container-lowest: '#ffffff'
  surface-container-low: '#eff4ff'
  surface-container: '#e5eeff'
  surface-container-high: '#dce9ff'
  surface-container-highest: '#d3e4fe'
  on-surface: '#0b1c30'
  on-surface-variant: '#4f4633'
  inverse-surface: '#213145'
  inverse-on-surface: '#eaf1ff'
  outline: '#817660'
  outline-variant: '#d3c5ac'
  surface-tint: '#785a00'
  primary: '#785a00'
  on-primary: '#ffffff'
  primary-container: '#eab308'
  on-primary-container: '#604700'
  inverse-primary: '#f7be1d'
  secondary: '#565e74'
  on-secondary: '#ffffff'
  secondary-container: '#dae2fd'
  on-secondary-container: '#5c647a'
  tertiary: '#805600'
  on-tertiary: '#ffffff'
  tertiary-container: '#f4ae34'
  on-tertiary-container: '#674400'
  error: '#ba1a1a'
  on-error: '#ffffff'
  error-container: '#ffdad6'
  on-error-container: '#93000a'
  primary-fixed: '#ffdf9a'
  primary-fixed-dim: '#f7be1d'
  on-primary-fixed: '#251a00'
  on-primary-fixed-variant: '#5a4300'
  secondary-fixed: '#dae2fd'
  secondary-fixed-dim: '#bec6e0'
  on-secondary-fixed: '#131b2e'
  on-secondary-fixed-variant: '#3f465c'
  tertiary-fixed: '#ffddb0'
  tertiary-fixed-dim: '#ffba46'
  on-tertiary-fixed: '#281800'
  on-tertiary-fixed-variant: '#614000'
  background: '#f8f9ff'
  on-background: '#0b1c30'
  surface-variant: '#d3e4fe'
typography:
  display-lg:
    fontFamily: Space Grotesk
    fontSize: 48px
    fontWeight: '700'
    lineHeight: 52px
    letterSpacing: -0.03em
  display-lg-mobile:
    fontFamily: Space Grotesk
    fontSize: 32px
    fontWeight: '700'
    lineHeight: 36px
    letterSpacing: -0.02em
  headline-xl:
    fontFamily: Space Grotesk
    fontSize: 36px
    fontWeight: '600'
    lineHeight: 40px
    letterSpacing: -0.02em
  headline-xl-mobile:
    fontFamily: Space Grotesk
    fontSize: 26px
    fontWeight: '600'
    lineHeight: 30px
    letterSpacing: -0.01em
  headline-lg:
    fontFamily: Space Grotesk
    fontSize: 28px
    fontWeight: '600'
    lineHeight: 32px
    letterSpacing: -0.01em
  headline-sm:
    fontFamily: Space Grotesk
    fontSize: 20px
    fontWeight: '500'
    lineHeight: 24px
    letterSpacing: 0em
  title-md:
    fontFamily: Space Grotesk
    fontSize: 16px
    fontWeight: '600'
    lineHeight: 20px
    letterSpacing: 0.02em
  body-lg:
    fontFamily: JetBrains Mono
    fontSize: 15px
    fontWeight: '400'
    lineHeight: 22px
    letterSpacing: -0.01em
  body-md:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '400'
    lineHeight: 18px
    letterSpacing: 0em
  body-sm:
    fontFamily: JetBrains Mono
    fontSize: 11px
    fontWeight: '400'
    lineHeight: 16px
    letterSpacing: 0.01em
  label-md:
    fontFamily: JetBrains Mono
    fontSize: 12px
    fontWeight: '600'
    lineHeight: 14px
    letterSpacing: 0.06em
  label-sm:
    fontFamily: JetBrains Mono
    fontSize: 10px
    fontWeight: '700'
    lineHeight: 12px
    letterSpacing: 0.08em
  telemetry-data:
    fontFamily: JetBrains Mono
    fontSize: 13px
    fontWeight: '500'
    lineHeight: 16px
    letterSpacing: 0em
spacing:
  gutter: 1rem
  gutter-mobile: 0.75rem
  margin: 1.5rem
  margin-mobile: 0.75rem
  space-xs: 0.25rem
  space-sm: 0.5rem
  space-md: 0.75rem
  space-lg: 1.25rem
  space-xl: 2rem
---

## Brand & Style

This design system establishes a high-precision, hardware-native brutalist console interface tailored for mission-critical distributed swarm computing, telemetry streaming, and AI pipeline orchestration. The aesthetic repudiates decorative ornamentation, organic curvature, and diffused blur effects in favor of an exacting, high-density control plane environment.

The visual language balances two core dynamics:
1. **Surgical Precision:** Strict rectilinear compartmentalization, zero-radius mechanical bounds, raw monospaced telemetry streams, and high-visibility status indicators reminiscent of industrial avionics and server room control racks.
2. **Enterprise Utility:** Crisp, pure white primary work planes balanced against cold technical slates, ensuring high-contrast data readability during prolonged monitoring sessions without visual fatigue.

The resulting experience delivers authoritative control, zero operational latency in visual comprehension, and absolute mechanical confidence for systems engineers, AI infrastructure operators, and distributed systems architects.

## Colors

The palette leverages high-visibility industrial hazard yellow as a vitalizing operative accent across a field of stark whites, cold slates, and deep charcoal structural elements.

- **Primary (`#EAB308`):** Hazard yellow. Denotes active compute cycles, cluster focus states, interactive prompts, and operative signals. It is paired with `#0F172A` text to preserve strict WCAG AAA contrast ratios.
- **Secondary (`#0F172A`):** Deep midnight slate. Utilized for mechanical framing, dominant display headers, primary terminal headers, and high-priority structural delineations.
- **Tertiary (`#CA8A04`):** Industrial deep amber. Serves as a tactile hover, secondary state accent, warning tier indicator, and telemetry threshold flag.
- **Neutral (`#64748B`):** Cool slate. Forms the middle telemetry scale, labels, inactive borders, and structural metadata.

### Surface Tiers & System Values
- **Canvas Root:** `#FFFFFF` (Pure crisp white workspace).
- **Surface Level 1 (Container Panel):** `#F8FAFC` (Subtle cold slate ground).
- **Surface Level 2 (Module Cell / Recessed Basin):** `#F1F5F9`.
- **Surface Level 3 (Terminal / Telemetry Well):** `#E2E8F0`.
- **Structural Dividers & Outlines:** `#E2E8F0` (Default), `#CBD5E1` (Active/Hover), `#0F172A` (Hard boundary emphasis).
- **High-Alert Diagnostics:** `#DC2626` (Node failure/halt), `#16A34A` (Nominal cluster sync), `#2563EB` (Active pipe transmission).

## Typography

Typography functions as visual instrumentation. Headlines engineered in **Space Grotesk** project structural firmness, technical weight, and modern geometric balance. All informational payloads, data grids, telemetry strings, command lines, and systemic status readouts reside strictly in **JetBrains Mono**.

### Rules of Usage
- **Uppercase Discipline:** Structural section identifiers, table headers, matrix keys, and state badges must be rendered in uppercase JetBrains Mono with expanded tracking (`0.06em` to `0.08em`).
- **Tabular Figures:** Monospace numerals are default across all monitoring modules to ensure strict vertical alignment in live dynamic tables.
- **Hierarchy Integrity:** Space Grotesk is reserved strictly for module naming, page anchors, and high-level architectural metrics. Under no circumstance is body prose or operational feedback set in proportional fonts.

## Layout & Spacing

The layout is built upon a deterministic 4px computational grid configured as an unbroken dense matrix. Content conforms to an ultra-dense, multi-pane docking architecture optimized for widescreen engineering operations and command center displays.

### Layout Topology
- **Desktop (1440px+):** Fixed horizontal top telemetry rail (height: 48px), persistent left systemic navigation dock (width: 240px or 64px collapsed), flanked by a fluid 12-column sub-grid with 1rem (`16px`) gutters. Panels share borders directly with zero dead space.
- **Tablet (768px - 1439px):** Responsive 8-column layout. Multi-tier node matrixes fold into vertically stacked panels with explicit dividers. Left dock collapses to micro-icon rail.
- **Mobile (< 768px):** Single-column stacked telemetry stack. Gutter drops to `0.75rem` (`12px`) and margins to `0.75rem` (`12px`). Critical health gauges take priority; secondary socket readouts shift to expandable drawers.

### Spacing Philosophy
Negative space is deliberately constrained to minimize scanning travel time. Information density is prioritized: internal padding for console panels adheres to `space-sm` (`8px`) or `space-md` (`12px`), preventing loose or hollow compositions.

## Elevation & Depth

This design system rejects blurred ambient shadows and skeuomorphic drop shadows. Depth and hierarchy are achieved entirely through **tactile surface stratification, border encasement, and planar layering**:

1. **Planar Tiering:** Base work areas use `#FFFFFF`. Embedded monitor clusters sink into `#F8FAFC`. Secondary tool matrices and terminal trays rest on `#F1F5F9`.
2. **Sharp Contrast Framing:** Panels are delimited by crisp 1px solid borders (`#E2E8F0`). Focused, active, or alarming containers receive an absolute 1px or 2px solid border in `#0F172A` or `#EAB308`.
3. **Hard Offset Elevation (Operative Shadows):** Floating dialogs, command palettes (HUDs), and drop menus utilize pure brutalist hard offsets without blur:
   - `box-shadow: 2px 2px 0px 0px #0F172A` (Level 1: Popovers, context menus)
   - `box-shadow: 4px 4px 0px 0px #0F172A` (Level 2: Modals, master search console)
4. **Recessed Wells:** Read-only system logs, telemetry feeds, and terminal monitors employ an inner framing line (`border: 1px solid #CBD5E1; background-color: #F8FAFC;`) to simulate recessed physical hardware displays.

## Shapes

The shape system is strictly **sharp (roundedness 0)**. Every interface component—including buttons, input nodes, modal viewports, badges, segmented tabs, and diagnostic panels—is constructed with zero border radius (`0px`).

### Rationale & Rules
- **Mechanical Uniformity:** Radii are eliminated to emulate modular industrial rack hardware and tactical avionics displays.
- **Perimeter Snapping:** Corners form clean right angles that align flush against adjacent panels, enabling shared-border multi-pane terminal grids.
- **Edge Accents:** Selected elements (such as critical alert banners or active tab indicators) may feature a 45-degree corner notch or 3px primary yellow left-edge accent line to reinforce the industrial aesthetic without introducing rounded geometry.

## Components

### Buttons
- **Primary:** Background `#EAB308`, text `#0F172A`, 1px solid `#0F172A`. Zero border radius. Hover shifts to `#CA8A04`. Active triggers a 1px downward translation. Text set in uppercase JetBrains Mono with 1px letter spacing.
- **Secondary / Console:** Background `#FFFFFF`, text `#0F172A`, 1px solid `#CBD5E1`. Hover shifts background to `#F1F5F9` and border to `#0F172A`.
- **Destructive / Halt:** Background `#FFFFFF`, text `#DC2626`, 1px solid `#DC2626`. Hover shifts to background `#DC2626` with text `#FFFFFF`.
- **Telemetry Micro-Action:** Compact height (24px), font size 10px, padding `0 8px`, border 1px solid `#E2E8F0`.

### Chips & Badges
- **Status Badges:** Completely squared corners. Height 20px. Monospace uppercase text (`label-sm`).
  - *Active Swarm:* Background `#FEF08A`, text `#854D0E`, border 1px solid `#EAB308`.
  - *Node Online:* Background `#DCFCE7`, text `#166534`, border 1px solid `#86EFAC`.
  - *Cluster Fault:* Background `#FEE2E2`, text `#991B1B`, border 1px solid `#FCA5A5`.
  - *Idle / Neutral:* Background `#F1F5F9`, text `#475569`, border 1px solid `#CBD5E1`.

### Lists & Telemetry Tables
- Rows feature continuous 1px bottom borders in `#E2E8F0`. 
- Alternating row zebra striping using `#FFFFFF` and `#F8FAFC`.
- Row hover states trigger an instant switch to `#FEFCE8` (subtle yellow tint) with an active 2px left border marker in `#EAB308`.
- Column headers are sticky, set on `#F1F5F9` with bold uppercase monospaced labels and 1px bottom borders in `#CBD5E1`.

### Checkboxes & Radio Controls
- **Checkboxes:** Pure square (14px x 14px), 1px solid `#0F172A`, background `#FFFFFF`. Selected state fills with `#EAB308` with a sharp, centered black mark.
- **Radios:** Mechanical squares with an inner nested square indicator instead of circular targets. Selected state displays an inner solid 6px `#0F172A` box.

### Input Fields & Terminal Consoles
- Background `#FFFFFF`, border 1px solid `#CBD5E1`, text `#0F172A`, typography `body-md` (JetBrains Mono).
- Focus state: Outline 1px solid `#0F172A`, box-shadow `2px 2px 0px 0px #EAB308`.
- Prefix and suffix markers (e.g., `shac://`, `node_id:`) are encased in `#F1F5F9` blocks separated by 1px vertical borders.

### Cards & Panels
- Constructed with `#FFFFFF` or `#F8FAFC` base fill, wrapped in a 1px solid `#E2E8F0` frame.
- Header bars are distinctly sectioned off with a 1px bottom border, hosting panel titles in Space Grotesk along with real-time socket ping indicators (e.g., `4ms [LIVE]`).
- Modular panels support multi-pane docking where borders collapse together without double-thickness artifacts.