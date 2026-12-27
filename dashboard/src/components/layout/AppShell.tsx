"use client";

import { isFeatureEnabled } from "@/lib/demo";
import { useLocale } from "@/lib/locale-context";
import { AlertsRuntime } from "@/components/alerts/AlertsRuntime";
import { AssistantPanel } from "@/components/assistant/AssistantPanel";
import { StartupRecovery } from "@/components/shared/StartupRecovery";
import { WorkspaceBackupDialog } from "@/components/workspace/WorkspaceBackupDialog";
import { DemoBanner } from "./DemoBanner";
import { ServiceWorkerManager } from "@/components/pwa/ServiceWorkerManager";
import { OutboxManager } from "@/components/offline/OutboxManager";
import { OutboxStatus } from "@/components/offline/OutboxStatus";
import { LegalNotice } from "./LegalNotice";
import { MarketStrip } from "./MarketStrip";
import { MobileNav } from "./MobileNav";
import { OfflineBanner } from "./OfflineBanner";
import { SiteFooter } from "./SiteFooter";
import { SiteHeader } from "./SiteHeader";
import { SessionNotice } from "./SessionNotice";
import { ShellProvider } from "./shell-context";

/**
 * Scroll-linked top navigation + market strip above the page, site footer below; drawer menu on
 * small screens; the legal notice on a visitor's first page view; the AI assistant sheet.
 */
export function AppShell({ children }: { children: React.ReactNode }) {
  const { t } = useLocale();
  return (
    <ShellProvider>
      <a
        href="#main-content"
        className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-[60] focus:rounded-md focus:bg-foreground focus:px-3 focus:py-2 focus:text-sm focus:font-semibold focus:text-background"
      >
        {t("shell.skipToContent")}
      </a>
      <div className="flex min-h-dvh flex-col">
        <SiteHeader />
        <MarketStrip />
        <SessionNotice />
        <DemoBanner />
        <OfflineBanner />
        {isFeatureEnabled("mutations") ? <OutboxStatus /> : null}
        <StartupRecovery />
        <main id="main-content" tabIndex={-1} className="flex-1 px-4 pb-12 pt-6 outline-none md:px-6 md:pt-8">
          {children}
        </main>
        <SiteFooter />
      </div>
      <MobileNav />
      <LegalNotice />
      <WorkspaceBackupDialog />
      <AssistantPanel />
      {isFeatureEnabled("serviceWorker") ? <ServiceWorkerManager /> : null}
      {isFeatureEnabled("mutations") ? <OutboxManager /> : null}
      {isFeatureEnabled("pushNotifications") ? <AlertsRuntime /> : null}
    </ShellProvider>
  );
}
