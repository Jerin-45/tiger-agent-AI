import { useCallback, useEffect, useState } from "react";

interface MetaStatus {
  connected: boolean;
  mode: "live_meta_api" | "demo";
  api_version: string;
  required_permissions: string[];
  setup_steps: string[];
}

interface AdAccount {
  id: number;
  account_id: string;
  client_name: string;
  currency: string;
  status: string;
  is_demo: number;
}

interface CampaignDraft {
  id: number;
  ad_account_id: string;
  name: string;
  objective: string;
  daily_budget_inr: number;
  status: string;
  meta_campaign_id: string;
  is_demo: boolean;
  ad_copy: { headline?: string; primary_text?: string; call_to_action?: string };
  audience: { locations?: string[]; age_min?: number; age_max?: number; interests?: string[] };
}

interface InsightsResponse {
  ad_account_id: string;
  data_source: "live_meta_api" | "demo";
  is_demo: boolean;
  demo_notice?: string;
  summary: {
    spend_formatted: string;
    impressions: number;
    clicks: number;
    conversions: number;
    cpc_inr: number;
    cpm_inr: number;
    ctr_percent: number;
    cpa_inr: number;
    roas: number;
  };
  campaigns: Array<{
    campaign_name: string;
    spend_formatted: string;
    cpc_inr: number;
    cpm_inr: number;
    ctr_percent: number;
    cpa_inr: number;
    roas: number;
  }>;
}

interface MetaAdsPageProps {
  onLogEvent: (
    source: string,
    message: string,
    level?: "info" | "warn" | "error"
  ) => void;
}

async function getApiConfig() {
  if (window.tigerAPI) {
    return window.tigerAPI.getApiConfig();
  }
  return { baseUrl: "http://127.0.0.1:8765", apiToken: "" };
}

export function MetaAdsPage({ onLogEvent }: MetaAdsPageProps) {
  const [metaStatus, setMetaStatus] = useState<MetaStatus | null>(null);
  const [accounts, setAccounts] = useState<AdAccount[]>([]);
  const [selectedAccount, setSelectedAccount] = useState<string>("act_demo_1001");
  const [campaigns, setCampaigns] = useState<CampaignDraft[]>([]);
  const [insights, setInsights] = useState<InsightsResponse | null>(null);
  const [reportText, setReportText] = useState<string>("");
  const [error, setError] = useState<string | null>(null);

  const [newActId, setNewActId] = useState("");
  const [newClientName, setNewClientName] = useState("");

  const [campName, setCampName] = useState("Lead Gen Q1");
  const [offer, setOffer] = useState("AI Business Automation");
  const [monthlyBudget, setMonthlyBudget] = useState("15000");

  const loadData = useCallback(async () => {
    try {
      const cfg = await getApiConfig();
      const headers = { "X-API-Token": cfg.apiToken };
      const [sRes, aRes, cRes] = await Promise.all([
        fetch(`${cfg.baseUrl}/api/meta-ads/status`, { headers }),
        fetch(`${cfg.baseUrl}/api/meta-ads/accounts`, { headers }),
        fetch(`${cfg.baseUrl}/api/meta-ads/campaigns`, { headers }),
      ]);
      if (sRes.ok) setMetaStatus((await sRes.json()) as MetaStatus);
      if (aRes.ok) {
        const aData = (await aRes.json()) as { accounts: AdAccount[] };
        setAccounts(aData.accounts);
        if (aData.accounts.length > 0) {
          setSelectedAccount((prev) => prev || aData.accounts[0].account_id);
        }
      }
      if (cRes.ok) {
        setCampaigns(((await cRes.json()) as { campaigns: CampaignDraft[] }).campaigns);
      }
    } catch {
      // Ignore transient load error
    }
  }, []);

  const loadInsightsAndReport = useCallback(async (accountId: string) => {
    if (!accountId) return;
    try {
      const cfg = await getApiConfig();
      const headers = { "X-API-Token": cfg.apiToken };
      const [iRes, rRes] = await Promise.all([
        fetch(`${cfg.baseUrl}/api/meta-ads/insights/${accountId}`, { headers }),
        fetch(`${cfg.baseUrl}/api/meta-ads/report/${accountId}`, { headers }),
      ]);
      if (iRes.ok) setInsights((await iRes.json()) as InsightsResponse);
      if (rRes.ok) {
        const rData = (await rRes.json()) as { report_text: string };
        setReportText(rData.report_text);
      }
    } catch {
      // Ignore
    }
  }, []);

  useEffect(() => {
    void loadData();
  }, [loadData]);

  useEffect(() => {
    void loadInsightsAndReport(selectedAccount);
  }, [loadInsightsAndReport, selectedAccount]);

  const apiPost = async (path: string, body: Record<string, unknown> = {}) => {
    setError(null);
    const cfg = await getApiConfig();
    const res = await fetch(`${cfg.baseUrl}${path}`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Token": cfg.apiToken,
      },
      body: JSON.stringify(body),
    });
    const data = (await res.json()) as { detail?: string };
    if (!res.ok) {
      throw new Error(data.detail || `HTTP ${res.status}`);
    }
    return data;
  };

  const handleGenerateAndDraft = async () => {
    try {
      const strategy = (await apiPost("/api/meta-ads/campaigns/strategy", {
        client_name: selectedAccount,
        product_or_service: offer,
        monthly_budget_inr: Number(monthlyBudget),
      })) as {
        ad_copy: Record<string, unknown>;
        audience: Record<string, unknown>;
        budget_recommendation: { recommended_daily_inr: number };
      };

      await apiPost("/api/meta-ads/campaigns/draft", {
        ad_account_id: selectedAccount,
        name: campName,
        objective: "OUTCOME_LEADS",
        daily_budget_inr: strategy.budget_recommendation.recommended_daily_inr,
        audience: strategy.audience,
        ad_copy: strategy.ad_copy,
      });
      onLogEvent("META ADS", `Created campaign draft '${campName}'`, "info");
      void loadData();
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to create draft");
    }
  };

  return (
    <div className="max-w-6xl mx-auto space-y-5">
      {/* Header & Live vs Demo Banner */}
      <div className="rounded-2xl bg-[#111827]/90 border border-[#00D9FF]/25 p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-3">
          <div>
            <h2 className="text-lg font-bold tracking-wide text-[#F8FAFC]">
              Meta Ads Management Agent
            </h2>
            <p className="text-xs text-[#F8FAFC]/60">
              Official Meta Marketing API • Multi-account management, strategy,
              CPC/CPM/CTR/CPA/ROAS &amp; approval gates
            </p>
          </div>
          <span
            className={`px-3 py-1 rounded-full text-xs font-mono uppercase border ${
              metaStatus?.connected
                ? "bg-[#00D9FF]/15 text-[#00D9FF] border-[#00D9FF]/40"
                : "bg-[#FF9D00]/15 text-[#FF9D00] border-[#FF9D00]/45"
            }`}
          >
            {metaStatus?.connected
              ? `LIVE META API (${metaStatus.api_version})`
              : "DEMONSTRATION DATA MODE"}
          </span>
        </div>

        {!metaStatus?.connected && (
          <div className="rounded-xl border border-[#FF9D00]/40 bg-[#FF9D00]/10 px-4 py-2.5 text-xs text-[#FF9D00]">
            <strong>Demonstration Data Active:</strong> No{" "}
            <span className="font-mono">META_ACCESS_TOKEN</span> is configured in{" "}
            <span className="font-mono">.env</span>. Metrics shown below for demo
            accounts are demonstration data only.
          </div>
        )}

        {error && (
          <div className="rounded-xl border border-rose-500/40 bg-rose-500/10 px-4 py-2.5 text-xs text-rose-300">
            {error}
          </div>
        )}
      </div>

      {/* Ad Accounts & Insights */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        <div className="lg:col-span-5 rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              Authorized Client Ad Accounts
            </h3>
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/meta-ads/accounts/sync").then(() => void loadData()).catch((e) => setError(e.message))
              }
              className="px-3 py-1 rounded-lg text-xs bg-[#00D9FF]/15 text-[#00D9FF] border border-[#00D9FF]/35 cursor-pointer"
            >
              Sync Accounts
            </button>
          </div>

          <div className="flex gap-2">
            <input
              value={newActId}
              onChange={(e) => setNewActId(e.target.value)}
              placeholder="act_123456789"
              className="w-36 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-2.5 py-1.5 text-xs font-mono"
            />
            <input
              value={newClientName}
              onChange={(e) => setNewClientName(e.target.value)}
              placeholder="Client Name"
              className="flex-1 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-2.5 py-1.5 text-xs"
            />
            <button
              type="button"
              onClick={() =>
                void apiPost("/api/meta-ads/accounts", {
                  account_id: newActId,
                  client_name: newClientName,
                }).then(() => {
                  setNewActId("");
                  setNewClientName("");
                  void loadData();
                }).catch((e) => setError(e.message))
              }
              className="px-3 py-1.5 rounded-lg bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
            >
              Add
            </button>
          </div>

          <div className="space-y-1.5 max-h-44 overflow-y-auto">
            {accounts.map((acc) => (
              <button
                key={acc.account_id}
                type="button"
                onClick={() => setSelectedAccount(acc.account_id)}
                className={`w-full text-left rounded-xl px-3 py-2 text-xs border cursor-pointer flex justify-between ${
                  selectedAccount === acc.account_id
                    ? "bg-[#00D9FF]/12 border-[#00D9FF]/45 text-[#00D9FF]"
                    : "bg-[#080C14] border-[#00D9FF]/15 text-[#F8FAFC]/80"
                }`}
              >
                <span>{acc.client_name}</span>
                <span className="font-mono text-[10px]">
                  {acc.account_id} {acc.is_demo ? "[DEMO]" : "[LIVE]"}
                </span>
              </button>
            ))}
          </div>
        </div>

        {/* Performance Metrics */}
        <div className="lg:col-span-7 rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-3">
          <div className="flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
              CPC, CPM, CTR, CPA &amp; ROAS Reporting
            </h3>
            {insights && (
              <span className="text-[10px] font-mono text-[#FF9D00]">
                SOURCE: {insights.is_demo ? "DEMO DATA" : "LIVE META API"}
              </span>
            )}
          </div>

          {insights && (
            <>
              <div className="grid grid-cols-3 sm:grid-cols-5 gap-2.5 text-center">
                {[
                  ["CPC", `₹${insights.summary.cpc_inr}`],
                  ["CPM", `₹${insights.summary.cpm_inr}`],
                  ["CTR", `${insights.summary.ctr_percent}%`],
                  ["CPA", `₹${insights.summary.cpa_inr}`],
                  ["ROAS", `${insights.summary.roas}x`],
                ].map(([label, val]) => (
                  <div
                    key={label}
                    className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-2.5"
                  >
                    <div className="text-[10px] text-[#F8FAFC]/50">{label}</div>
                    <div className="text-sm font-bold font-mono text-[#00D9FF]">
                      {val}
                    </div>
                  </div>
                ))}
              </div>
              <pre className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3 text-xs font-mono text-[#F8FAFC]/80 whitespace-pre-wrap">
                {reportText}
              </pre>
            </>
          )}
        </div>
      </div>

      {/* Campaign Draft Generator & Approval Controls */}
      <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-4">
        <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
          Create Campaign Draft (Ad Copy + Audience + Budget)
        </h3>
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-2">
          <input
            value={campName}
            onChange={(e) => setCampName(e.target.value)}
            placeholder="Campaign Name"
            className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
          />
          <input
            value={offer}
            onChange={(e) => setOffer(e.target.value)}
            placeholder="Product / Service"
            className="sm:col-span-2 bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
          />
          <input
            value={monthlyBudget}
            onChange={(e) => setMonthlyBudget(e.target.value)}
            placeholder="Monthly Budget INR"
            className="bg-[#080C14] border border-[#00D9FF]/25 rounded-lg px-3 py-1.5 text-xs"
          />
        </div>
        <button
          type="button"
          onClick={() => void handleGenerateAndDraft()}
          className="px-4 py-2 rounded-xl bg-[#00D9FF] text-[#080C14] text-xs font-semibold cursor-pointer"
        >
          Generate Strategy &amp; Save Draft
        </button>

        <div className="space-y-2">
          {campaigns.map((c) => (
            <div
              key={c.id}
              className="rounded-xl bg-[#080C14] border border-[#00D9FF]/15 p-3.5 text-xs space-y-2"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <strong className="text-[#F8FAFC]">{c.name}</strong> ({c.ad_account_id}) •
                  ₹{c.daily_budget_inr}/day •{" "}
                  <span className="font-mono text-[#FF9D00]">
                    [{c.status.toUpperCase()}]
                  </span>
                </div>
                <div className="flex gap-2">
                  {c.status === "draft" && (
                    <button
                      type="button"
                      onClick={() =>
                        void apiPost(`/api/meta-ads/campaigns/${c.id}/publish`, {
                          confirmed: true,
                        }).then(() => void loadData()).catch((e) => setError(e.message))
                      }
                      className="px-3 py-1 rounded-lg bg-[#FF9D00] text-[#080C14] font-semibold cursor-pointer"
                    >
                      Approve &amp; Publish
                    </button>
                  )}
                  <button
                    type="button"
                    onClick={() =>
                      void apiPost(`/api/meta-ads/campaigns/${c.id}/budget`, {
                        daily_budget_inr: c.daily_budget_inr + 250,
                        confirmed: true,
                      }).then(() => void loadData()).catch((e) => setError(e.message))
                    }
                    className="px-3 py-1 rounded-lg bg-[#111827] border border-[#00D9FF]/30 text-[#00D9FF] cursor-pointer"
                  >
                    Approve +₹250/day
                  </button>
                  {(c.status === "published" || c.status === "paused") && (
                    <button
                      type="button"
                      onClick={() =>
                        void apiPost(`/api/meta-ads/campaigns/${c.id}/status`, {
                          status: c.status === "published" ? "paused" : "published",
                          confirmed: true,
                        }).then(() => void loadData()).catch((e) => setError(e.message))
                      }
                      className="px-3 py-1 rounded-lg bg-[#111827] border border-[#FF9D00]/40 text-[#FF9D00] cursor-pointer"
                    >
                      {c.status === "published" ? "Approve Pause" : "Approve Resume"}
                    </button>
                  )}
                </div>
              </div>
              {c.ad_copy?.headline && (
                <div className="text-[#F8FAFC]/70">
                  <strong>Ad Copy:</strong> {c.ad_copy.headline} — {c.ad_copy.primary_text}
                </div>
              )}
            </div>
          ))}
        </div>
      </div>

      {/* Meta Developer Setup Instructions */}
      {metaStatus && (
        <div className="rounded-2xl bg-[#111827]/85 border border-[#00D9FF]/20 p-5 space-y-2 text-xs">
          <h3 className="text-xs font-semibold uppercase tracking-[0.18em] text-[#00D9FF]">
            How to Connect a Meta Developer Account
          </h3>
          <ol className="list-decimal list-inside space-y-1 text-[#F8FAFC]/80">
            {metaStatus.setup_steps.map((step) => (
              <li key={step}>{step}</li>
            ))}
          </ol>
        </div>
      )}
    </div>
  );
}
