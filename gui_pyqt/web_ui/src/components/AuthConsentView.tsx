import { useEffect, useState } from "react";
import { motion } from "framer-motion";
import { Check, Loader2, Moon, Sun } from "lucide-react";
import type { AuthState, ThemeMode } from "../types";

interface AuthConsentViewProps {
  theme: ThemeMode;
  authState: AuthState;
  onToggleTheme: () => void;
  onContinueWithGoogle: () => void;
  onSignOut: () => void;
  onSync?: () => void;
}

function GoogleIcon() {
  return (
    <svg viewBox="0 0 24 24" className="h-5 w-5 shrink-0" aria-hidden="true">
      <path
        fill="#4285F4"
        d="M23.49 12.27c0-.79-.07-1.55-.2-2.27H12v4.51h6.44a5.5 5.5 0 0 1-2.39 3.61v3h3.87c2.26-2.08 3.57-5.15 3.57-8.85z"
      />
      <path
        fill="#34A853"
        d="M12 24c3.24 0 5.95-1.07 7.94-2.9l-3.87-3c-1.07.72-2.45 1.15-4.07 1.15-3.13 0-5.78-2.11-6.73-4.96H1.27v3.09A12 12 0 0 0 12 24z"
      />
      <path
        fill="#FBBC05"
        d="M5.27 14.29A7.2 7.2 0 0 1 4.89 12c0-.79.14-1.57.38-2.29V6.62H1.27A12 12 0 0 0 0 12c0 1.93.46 3.76 1.27 5.38l4-3.09z"
      />
      <path
        fill="#EA4335"
        d="M12 4.75c1.76 0 3.34.61 4.58 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.27 6.62l4 3.09C6.22 6.86 8.87 4.75 12 4.75z"
      />
    </svg>
  );
}

function MulticolorCenterWaves({ isDark }: { isDark: boolean }) {
  const baseOpacity = isDark ? 0.34 : 0.24;
  return (
    <div className="pointer-events-none absolute inset-0 flex items-center justify-center overflow-hidden">
      {/* Soft centered multicolor aura */}
      <motion.div
        animate={{ scale: [1, 1.08, 1], opacity: [0.45, 0.7, 0.45] }}
        transition={{ duration: 9, repeat: Infinity, ease: "easeInOut" }}
        className="absolute h-[420px] w-[780px] rounded-full blur-3xl"
        style={{
          background: isDark
            ? "radial-gradient(circle at 30% 50%, rgba(56,189,248,0.18), transparent 55%), radial-gradient(circle at 70% 50%, rgba(168,85,247,0.18), transparent 55%), radial-gradient(circle at 50% 60%, rgba(16,185,129,0.14), transparent 60%)"
            : "radial-gradient(circle at 30% 50%, rgba(56,189,248,0.18), transparent 55%), radial-gradient(circle at 70% 50%, rgba(236,72,153,0.14), transparent 55%), radial-gradient(circle at 50% 60%, rgba(99,102,241,0.14), transparent 60%)",
        }}
      />

      {/* Wave 1 */}
      <motion.svg
        viewBox="0 0 1440 360"
        preserveAspectRatio="none"
        className="absolute h-[360px] w-[140%] min-w-[1200px]"
        style={{ opacity: baseOpacity }}
        animate={{ x: ["-4%", "4%", "-4%"], y: [-8, 10, -8] }}
        transition={{ duration: 12, repeat: Infinity, ease: "easeInOut" }}
      >
        <defs>
          <linearGradient id="waveGrad1" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#38bdf8" stopOpacity="0" />
            <stop offset="25%" stopColor="#38bdf8" stopOpacity="0.9" />
            <stop offset="50%" stopColor="#6366f1" stopOpacity="0.9" />
            <stop offset="75%" stopColor="#ec4899" stopOpacity="0.9" />
            <stop offset="100%" stopColor="#ec4899" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path
          fill="none"
          stroke="url(#waveGrad1)"
          strokeWidth="2.5"
          d="M0,180 C240,90 480,270 720,180 C960,90 1200,270 1440,180"
        />
      </motion.svg>

      {/* Wave 2 */}
      <motion.svg
        viewBox="0 0 1440 360"
        preserveAspectRatio="none"
        className="absolute h-[360px] w-[145%] min-w-[1200px]"
        style={{ opacity: baseOpacity * 0.9 }}
        animate={{ x: ["4%", "-5%", "4%"], y: [10, -10, 10] }}
        transition={{ duration: 15, repeat: Infinity, ease: "easeInOut" }}
      >
        <defs>
          <linearGradient id="waveGrad2" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#10b981" stopOpacity="0" />
            <stop offset="25%" stopColor="#10b981" stopOpacity="0.85" />
            <stop offset="50%" stopColor="#38bdf8" stopOpacity="0.85" />
            <stop offset="75%" stopColor="#a855f7" stopOpacity="0.85" />
            <stop offset="100%" stopColor="#a855f7" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path
          fill="none"
          stroke="url(#waveGrad2)"
          strokeWidth="2"
          d="M0,195 C280,275 520,85 760,175 C1000,265 1220,95 1440,175"
        />
      </motion.svg>

      {/* Wave 3 */}
      <motion.svg
        viewBox="0 0 1440 360"
        preserveAspectRatio="none"
        className="absolute h-[360px] w-[135%] min-w-[1200px]"
        style={{ opacity: baseOpacity * 0.75 }}
        animate={{ x: ["-3%", "3%", "-3%"], y: [-14, 8, -14] }}
        transition={{ duration: 18, repeat: Infinity, ease: "easeInOut" }}
      >
        <defs>
          <linearGradient id="waveGrad3" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#f59e0b" stopOpacity="0" />
            <stop offset="25%" stopColor="#f59e0b" stopOpacity="0.8" />
            <stop offset="50%" stopColor="#ec4899" stopOpacity="0.8" />
            <stop offset="75%" stopColor="#6366f1" stopOpacity="0.8" />
            <stop offset="100%" stopColor="#6366f1" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path
          fill="none"
          stroke="url(#waveGrad3)"
          strokeWidth="1.75"
          d="M0,165 C220,245 460,105 700,195 C940,285 1180,105 1440,165"
        />
      </motion.svg>

      {/* Wave 4 */}
      <motion.svg
        viewBox="0 0 1440 360"
        preserveAspectRatio="none"
        className="absolute h-[360px] w-[150%] min-w-[1200px]"
        style={{ opacity: baseOpacity * 0.6 }}
        animate={{ x: ["3%", "-3%", "3%"], y: [6, -12, 6] }}
        transition={{ duration: 21, repeat: Infinity, ease: "easeInOut" }}
      >
        <defs>
          <linearGradient id="waveGrad4" x1="0%" y1="0%" x2="100%" y2="0%">
            <stop offset="0%" stopColor="#a855f7" stopOpacity="0" />
            <stop offset="30%" stopColor="#a855f7" stopOpacity="0.75" />
            <stop offset="55%" stopColor="#10b981" stopOpacity="0.75" />
            <stop offset="80%" stopColor="#38bdf8" stopOpacity="0.75" />
            <stop offset="100%" stopColor="#38bdf8" stopOpacity="0" />
          </linearGradient>
        </defs>
        <path
          fill="none"
          stroke="url(#waveGrad4)"
          strokeWidth="1.5"
          d="M0,205 C300,120 560,260 820,165 C1080,75 1260,245 1440,190"
        />
      </motion.svg>
    </div>
  );
}

export function AuthConsentView({
  theme,
  authState,
  onToggleTheme,
  onContinueWithGoogle,
  onSignOut,
  onSync,
}: AuthConsentViewProps) {
  const isDark = theme === "dark";
  const [launching, setLaunching] = useState(false);

  const isSuccess = authState.authenticated && !authState.restricted;

  useEffect(() => {
    if (authState.auth_error || authState.authenticated) {
      setLaunching(false);
    }
  }, [authState.auth_error, authState.authenticated]);

  const handleGoogleClick = () => {
    setLaunching(true);
    onContinueWithGoogle();
  };

  return (
    <div
      className={`relative flex h-screen w-screen flex-col items-center justify-center overflow-hidden p-6 transition-colors duration-300 ${
        isDark ? "keevgo-ambient-dark text-zinc-100" : "keevgo-ambient-light text-zinc-900"
      }`}
    >
      <MulticolorCenterWaves isDark={isDark} />

      <button
        type="button"
        onClick={onToggleTheme}
        className={`absolute right-6 top-6 z-10 flex items-center gap-2 rounded-full px-3 py-1.5 text-xs font-medium transition-opacity hover:opacity-80 ${
          isDark ? "text-zinc-300" : "text-zinc-700"
        }`}
      >
        {isDark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
        <span>{isDark ? "White Mode" : "Black Mode"}</span>
      </button>

      <motion.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        className="relative z-10 flex flex-col items-center justify-center text-center"
      >
        <h1
          className={`select-none text-6xl font-bold tracking-tight sm:text-7xl ${
            isDark ? "text-white" : "text-zinc-950"
          }`}
        >
          KeevGO
        </h1>

        {authState.restricted ? (
          <div className="mt-8 flex flex-col items-center gap-4">
            <p className={`max-w-sm text-sm ${isDark ? "text-rose-400" : "text-rose-600"}`}>
              {authState.restriction_reason || "Account access restricted."}
            </p>
            <div className="flex items-center gap-4">
              {onSync && (
                <button
                  type="button"
                  onClick={onSync}
                  className={`px-4 py-2 text-sm font-medium transition-opacity hover:opacity-75 ${
                    isDark ? "text-zinc-200" : "text-zinc-800"
                  }`}
                >
                  Refresh
                </button>
              )}
              <button
                type="button"
                onClick={onSignOut}
                className={`px-4 py-2 text-sm font-medium transition-opacity hover:opacity-75 ${
                  isDark ? "text-rose-400" : "text-rose-600"
                }`}
              >
                Sign Out
              </button>
            </div>
          </div>
        ) : (
          <div className="mt-8 flex flex-col items-center gap-4">
            <motion.button
              type="button"
              whileHover={{ scale: launching || isSuccess ? 1 : 1.02 }}
              whileTap={{ scale: launching || isSuccess ? 1 : 0.98 }}
              onClick={handleGoogleClick}
              disabled={launching || isSuccess}
              className={`flex items-center justify-center gap-3 rounded-full px-6 py-3 text-base font-medium transition-colors duration-300 ${
                isSuccess
                  ? "text-emerald-500"
                  : launching
                  ? isDark
                    ? "text-sky-400"
                    : "text-blue-600"
                  : isDark
                  ? "text-zinc-100 hover:bg-white/10"
                  : "text-zinc-900 hover:bg-black/5"
              }`}
            >
              {isSuccess ? (
                <>
                  <Check className="h-5 w-5 text-emerald-500" />
                  <span>Authenticated</span>
                </>
              ) : launching ? (
                <>
                  <Loader2 className="h-5 w-5 animate-spin" />
                  <span>Waiting for authentication... In Progress</span>
                </>
              ) : (
                <>
                  <GoogleIcon />
                  <span>Continue with Google</span>
                </>
              )}
            </motion.button>

            {authState.auth_error && !launching && !isSuccess && (
              <p className={`max-w-md text-xs ${isDark ? "text-rose-400" : "text-rose-600"}`}>
                {authState.auth_error}
              </p>
            )}
          </div>
        )}
      </motion.div>
    </div>
  );
}
