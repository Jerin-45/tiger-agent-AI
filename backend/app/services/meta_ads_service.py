"""Meta Marketing API service with strict approval gates and live/demo separation."""

from __future__ import annotations

import json
from typing import Any

from facebook_business.adobjects.adaccount import AdAccount
from facebook_business.adobjects.campaign import Campaign
from facebook_business.adobjects.user import User
from facebook_business.api import FacebookAdsApi
from google import genai

from app.config import get_gemini_api_key, get_meta_credentials, settings
from app.freelance_db import format_inr
from app.meta_ads_db import (
    create_campaign_draft,
    get_campaign_draft,
    list_ad_accounts,
    list_campaign_drafts,
    update_campaign_draft,
    upsert_ad_account,
)

REQUIRED_META_PERMISSIONS = ["ads_read", "ads_management", "business_management"]

META_DEVELOPER_SETUP_STEPS = [
    "Create a Meta Developer account at developers.facebook.com and create a Business-type App.",
    "Add the 'Marketing API' product to your Meta App.",
    "In Meta Business Suite, verify your Business Portfolio and assign yourself (or a System User) to the authorized client Ad Accounts.",
    "Generate a System User Access Token with 'ads_read', 'ads_management', and 'business_management' permissions.",
    "Set META_APP_ID, META_APP_SECRET, META_ACCESS_TOKEN, and META_API_VERSION=v21.0 in your local .env file (never commit .env) and restart TIGER AI.",
]


class MetaAdsServiceError(Exception):
    """Raised when Meta Ads operations fail or lack required approval."""


def _init_meta_api() -> dict[str, str] | None:
    creds = get_meta_credentials()
    if not creds["access_token"]:
        return None
    FacebookAdsApi.init(
        app_id=creds["app_id"] or None,
        app_secret=creds["app_secret"] or None,
        access_token=creds["access_token"],
        api_version=creds["api_version"],
    )
    return creds


def get_meta_connection_status() -> dict[str, Any]:
    """Return Meta API connection status without exposing tokens or secrets."""
    creds = get_meta_credentials()
    connected = len(creds["access_token"]) > 0
    return {
        "connected": connected,
        "mode": "live_meta_api" if connected else "demo",
        "api_version": creds["api_version"],
        "app_id_configured": len(creds["app_id"]) > 0,
        "app_secret_configured": len(creds["app_secret"]) > 0,
        "required_permissions": REQUIRED_META_PERMISSIONS,
        "setup_steps": META_DEVELOPER_SETUP_STEPS,
    }


def sync_authorized_ad_accounts() -> dict[str, Any]:
    """Sync authorized client ad accounts from Meta API, or seed clearly labeled demo accounts."""
    creds = _init_meta_api()
    if creds:
        try:
            me = User(fbid="me")
            accounts = me.get_ad_accounts(
                fields=["id", "account_id", "name", "currency", "account_status"]
            )
            synced = []
            for acc in accounts:
                synced.append(
                    upsert_ad_account(
                        account_id=str(acc.get("id", "")),
                        client_name=str(acc.get("name", "Meta Client")),
                        currency=str(acc.get("currency", "INR")),
                        status="authorized",
                        is_demo=False,
                    )
                )
            return {"data_source": "live_meta_api", "accounts": synced}
        except Exception as exc:
            raise MetaAdsServiceError(
                f"Failed to fetch authorized Meta ad accounts ({type(exc).__name__}): {exc}"
            ) from exc

    demo_accounts = [
        upsert_ad_account(
            account_id="act_demo_1001",
            client_name="Demo Client - Retail Store",
            currency="INR",
            status="demo",
            is_demo=True,
        ),
        upsert_ad_account(
            account_id="act_demo_1002",
            client_name="Demo Client - SaaS Leads",
            currency="INR",
            status="demo",
            is_demo=True,
        ),
    ]
    return {
        "data_source": "demo",
        "demo_notice": "DEMONSTRATION DATA — No META_ACCESS_TOKEN configured.",
        "accounts": demo_accounts,
    }


def generate_campaign_strategy(
    client_name: str,
    product_or_service: str,
    objective: str = "OUTCOME_LEADS",
    monthly_budget_inr: float = 15000.0,
    target_location: str = "India",
) -> dict[str, Any]:
    """Generate ad copy, target audience suggestions, and INR budget recommendations."""
    daily_inr = round(max(200.0, monthly_budget_inr / 30.0), 2)
    fallback = {
        "ad_copy": {
            "headline": f"{product_or_service} | Built for {target_location}",
            "primary_text": (
                f"Grow faster with {client_name}. Discover {product_or_service} "
                "with transparent pricing and rapid onboarding."
            ),
            "description": "Book a free consultation today.",
            "call_to_action": "LEARN_MORE" if objective == "OUTCOME_TRAFFIC" else "SIGN_UP",
        },
        "audience": {
            "locations": [target_location],
            "age_min": 22,
            "age_max": 48,
            "interests": [product_or_service, "Small Business", "Digital Marketing"],
            "placements": ["Facebook Feed", "Instagram Feed", "Instagram Reels"],
        },
        "budget_recommendation": {
            "recommended_daily_inr": daily_inr,
            "recommended_daily_formatted": format_inr(daily_inr),
            "recommended_monthly_inr": round(daily_inr * 30, 2),
            "recommended_monthly_formatted": format_inr(daily_inr * 30),
            "rationale": (
                f"Allocating {format_inr(daily_inr)}/day enables Meta's algorithm to exit "
                "the learning phase smoothly while controlling CPA."
            ),
        },
    }

    api_key = get_gemini_api_key()
    if api_key:
        try:
            client = genai.Client(api_key=api_key)
            prompt = (
                "Generate a Meta Ads campaign strategy in valid JSON ONLY:\n"
                '{"ad_copy":{"headline":"","primary_text":"","description":"","call_to_action":"LEARN_MORE"},'
                '"audience":{"locations":[""],"age_min":22,"age_max":45,"interests":[""],"placements":[""]},'
                '"budget_recommendation":{"recommended_daily_inr":500,"rationale":""}}\n'
                f"Client: {client_name}\nOffer: {product_or_service}\n"
                f"Objective: {objective}\nMonthly Budget (INR): {monthly_budget_inr}\nLocation: {target_location}"
            )
            resp = client.models.generate_content(
                model=settings.gemini_model,
                contents=prompt,
                config={"response_mime_type": "application/json"},
            )
            parsed = json.loads(resp.text or "{}")
            if "ad_copy" in parsed and "audience" in parsed:
                rec_daily = float(
                    parsed.get("budget_recommendation", {}).get(
                        "recommended_daily_inr", daily_inr
                    )
                )
                parsed.setdefault("budget_recommendation", {})
                parsed["budget_recommendation"]["recommended_daily_inr"] = rec_daily
                parsed["budget_recommendation"]["recommended_daily_formatted"] = format_inr(rec_daily)
                parsed["budget_recommendation"]["recommended_monthly_inr"] = round(rec_daily * 30, 2)
                parsed["budget_recommendation"]["recommended_monthly_formatted"] = format_inr(rec_daily * 30)
                return parsed
        except Exception:
            pass

    return fallback


def _compute_metrics(
    spend: float,
    impressions: int,
    clicks: int,
    conversions: int,
    conversion_value: float,
) -> dict[str, Any]:
    cpc = round(spend / clicks, 2) if clicks > 0 else 0.0
    cpm = round((spend / impressions) * 1000, 2) if impressions > 0 else 0.0
    ctr = round((clicks / impressions) * 100, 2) if impressions > 0 else 0.0
    cpa = round(spend / conversions, 2) if conversions > 0 else 0.0
    roas = round(conversion_value / spend, 2) if spend > 0 else 0.0
    return {
        "spend_inr": round(spend, 2),
        "spend_formatted": format_inr(spend),
        "impressions": impressions,
        "clicks": clicks,
        "conversions": conversions,
        "conversion_value_inr": round(conversion_value, 2),
        "cpc_inr": cpc,
        "cpm_inr": cpm,
        "ctr_percent": ctr,
        "cpa_inr": cpa,
        "roas": roas,
    }


def get_campaign_insights(ad_account_id: str) -> dict[str, Any]:
    """Fetch live Meta Insights or clearly labeled demonstration metrics."""
    creds = _init_meta_api()
    is_demo_account = ad_account_id.startswith("act_demo")

    if creds and not is_demo_account:
        try:
            account = AdAccount(ad_account_id)
            raw_insights = account.get_insights(
                fields=[
                    "campaign_name",
                    "spend",
                    "impressions",
                    "clicks",
                    "actions",
                    "action_values",
                ],
                params={"level": "campaign", "date_preset": "last_30d"},
            )
            campaigns = []
            tot_spend = tot_imp = tot_clicks = tot_conv = tot_val = 0.0
            for row in raw_insights:
                spend = float(row.get("spend", 0))
                imp = int(row.get("impressions", 0))
                clicks = int(row.get("clicks", 0))
                actions = row.get("actions") or []
                convs = sum(
                    int(float(a.get("value", 0)))
                    for a in actions
                    if a.get("action_type") in {"lead", "purchase", "omni_purchase"}
                )
                vals = row.get("action_values") or []
                conv_val = sum(float(v.get("value", 0)) for v in vals)
                metrics = _compute_metrics(spend, imp, clicks, convs, conv_val)
                metrics["campaign_name"] = str(row.get("campaign_name", "Campaign"))
                campaigns.append(metrics)
                tot_spend += spend
                tot_imp += imp
                tot_clicks += clicks
                tot_conv += convs
                tot_val += conv_val

            return {
                "ad_account_id": ad_account_id,
                "data_source": "live_meta_api",
                "is_demo": False,
                "summary": _compute_metrics(
                    tot_spend, int(tot_imp), int(tot_clicks), int(tot_conv), tot_val
                ),
                "campaigns": campaigns,
            }
        except Exception as exc:
            raise MetaAdsServiceError(
                f"Meta Insights API error ({type(exc).__name__}): {exc}"
            ) from exc

    # Clearly labeled demonstration data
    demo_campaigns = [
        {
            "campaign_name": "DEMO - Brand & Lead Gen",
            **_compute_metrics(
                spend=12400.0,
                impressions=84000,
                clicks=1920,
                conversions=64,
                conversion_value=49600.0,
            ),
        },
        {
            "campaign_name": "DEMO - Retargeting Conversions",
            **_compute_metrics(
                spend=6200.0,
                impressions=31000,
                clicks=930,
                conversions=42,
                conversion_value=37200.0,
            ),
        },
    ]
    return {
        "ad_account_id": ad_account_id,
        "data_source": "demo",
        "is_demo": True,
        "demo_notice": "DEMONSTRATION DATA ONLY — Connect a live Meta Developer token for real Insights.",
        "summary": _compute_metrics(18600.0, 115000, 2850, 106, 86800.0),
        "campaigns": demo_campaigns,
    }


def generate_client_performance_report(ad_account_id: str) -> dict[str, Any]:
    """Generate a client performance report with CPC, CPM, CTR, CPA, and ROAS."""
    insights = get_campaign_insights(ad_account_id)
    summary = insights["summary"]
    source_tag = "DEMO DATA" if insights["is_demo"] else "LIVE META MARKETING API"

    recommendations: list[str] = []
    if summary["ctr_percent"] < 1.5:
        recommendations.append("Refresh ad creatives and primary text to lift CTR above 1.5%.")
    else:
        recommendations.append("CTR is healthy; test lookalike audiences to scale winning ad sets.")
    if summary["roas"] < 2.0:
        recommendations.append("Shift budget toward retargeting to improve ROAS.")
    else:
        recommendations.append("ROAS is strong; consider a controlled 15-20% budget increase.")

    report_text = (
        f"Meta Ads Client Performance Report [{source_tag}]\n"
        f"Ad Account: {ad_account_id}\n"
        f"Spend: {summary['spend_formatted']} | Impressions: {summary['impressions']} | Clicks: {summary['clicks']}\n"
        f"CPC: {format_inr(summary['cpc_inr'])} | CPM: {format_inr(summary['cpm_inr'])} | CTR: {summary['ctr_percent']}%\n"
        f"Conversions: {summary['conversions']} | CPA: {format_inr(summary['cpa_inr'])} | ROAS: {summary['roas']}x"
    )
    return {
        "ad_account_id": ad_account_id,
        "data_source": insights["data_source"],
        "is_demo": insights["is_demo"],
        "report_text": report_text,
        "summary": summary,
        "recommendations": recommendations,
    }


def publish_campaign_draft(draft_id: int, confirmed: bool = False) -> dict[str, Any]:
    """Publish a campaign draft ONLY after explicit user confirmation."""
    if not confirmed:
        raise MetaAdsServiceError(
            "Explicit user approval is required before publishing advertisements."
        )

    draft = get_campaign_draft(draft_id)
    if not draft:
        raise MetaAdsServiceError("Campaign draft not found.")

    creds = _init_meta_api()
    if creds and not draft["ad_account_id"].startswith("act_demo") and not draft["is_demo"]:
        try:
            account = AdAccount(draft["ad_account_id"])
            created = account.create_campaign(
                params={
                    Campaign.Field.name: draft["name"],
                    Campaign.Field.objective: draft["objective"],
                    Campaign.Field.status: Campaign.Status.paused,
                    Campaign.Field.special_ad_categories: [],
                }
            )
            meta_id = str(created.get("id", ""))
            updated = update_campaign_draft(
                draft_id, status="published", meta_campaign_id=meta_id
            )
            return {"data_source": "live_meta_api", "campaign": updated}
        except Exception as exc:
            raise MetaAdsServiceError(
                f"Meta Campaign publish failed ({type(exc).__name__}): {exc}"
            ) from exc

    updated = update_campaign_draft(
        draft_id, status="published", meta_campaign_id=f"demo_camp_{draft_id}"
    )
    return {
        "data_source": "demo",
        "demo_notice": "Published in DEMO mode (no live Meta ad spend).",
        "campaign": updated,
    }


def update_campaign_budget(
    draft_id: int, new_daily_budget_inr: float, confirmed: bool = False
) -> dict[str, Any]:
    """Modify campaign daily budget ONLY after explicit user confirmation."""
    if not confirmed:
        raise MetaAdsServiceError(
            "Explicit user approval is required before changing campaign budgets."
        )
    if new_daily_budget_inr <= 0:
        raise MetaAdsServiceError("Daily budget must be greater than zero.")
    updated = update_campaign_draft(draft_id, daily_budget_inr=new_daily_budget_inr)
    if not updated:
        raise MetaAdsServiceError("Campaign draft not found.")
    return {"campaign": updated}


def modify_campaign_status(
    draft_id: int, new_status: str, confirmed: bool = False
) -> dict[str, Any]:
    """Pause or resume an active/published campaign ONLY after explicit confirmation."""
    if not confirmed:
        raise MetaAdsServiceError(
            "Explicit user approval is required before modifying active campaigns."
        )
    if new_status not in {"published", "paused"}:
        raise MetaAdsServiceError("Status must be 'published' or 'paused'.")
    updated = update_campaign_draft(draft_id, status=new_status)
    if not updated:
        raise MetaAdsServiceError("Campaign draft not found.")
    return {"campaign": updated}
