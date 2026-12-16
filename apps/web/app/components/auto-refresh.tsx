"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";

export function AutoRefresh({ intervalSeconds = 20, showRefreshButton = false }: { intervalSeconds?: number; showRefreshButton?: boolean }) {
  const router = useRouter();
  const [countdown, setCountdown] = useState(intervalSeconds);

  useEffect(() => {
    const tick = setInterval(() => {
      setCountdown((current) => {
        if (current <= 1) {
          router.refresh();
          return intervalSeconds;
        }
        return current - 1;
      });
    }, 1000);
    return () => clearInterval(tick);
  }, [intervalSeconds, router]);

  if (showRefreshButton) {
    return (
      <div className="backtestRefresh">
        <span>{countdown}s 后自动刷新</span>
        <button type="button" onClick={() => { router.refresh(); setCountdown(intervalSeconds); }}>刷新任务</button>
      </div>
    );
  }

  return <p>自动刷新倒计时：{countdown}s</p>;
}
