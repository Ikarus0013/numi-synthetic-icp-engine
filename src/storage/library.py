"""
ICP library storage - pre-built presets and user-saved ICPs.

Presets are bundled in code (no disk write needed).
User-saved ICPs are stored in data/icp_library.json.
"""

import uuid
from datetime import datetime, timezone
from .store import load_list, save_list
from ..models.library import LibraryICP, SaveICPRequest
from ..models.icp import ICPProfile, PsychographicDimension, EnvironmentalDimension, HistoricalDimension, SemanticDimension

_LIBRARY_FILE = "icp_library.json"

# ── Pre-built presets ────────────────────────────────────────────────────────

PRESET_ICPS: list[LibraryICP] = [

    # ── SaaS ────────────────────────────────────────────────────────────────

    LibraryICP(
        id="preset-saas-vp-marketing",
        vertical="saas",
        tags=["b2b", "saas", "marketing", "series-b", "pipeline"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-saas-vp-marketing",
            name="VP Marketing at Series B SaaS",
            description="A VP of Marketing at a 50-person B2B SaaS company, 18 months post-Series B, under board pressure to 3x pipeline before next raise. Heavy message fatigue, data-driven, skeptical of AI hype.",
            psychographic=PsychographicDimension(
                primary_ambitions=["3x pipeline before next raise", "Build a repeatable GTM motion", "Own revenue attribution end-to-end"],
                core_fears=["Missing pipeline targets", "Being seen as a cost center vs. revenue driver", "Losing budget to product team"],
                identity_statements=["I'm data-driven", "I build systems not campaigns", "I care about my team's success"],
                values=["measurability", "efficiency", "team autonomy"],
                pain_points=["Can't attribute revenue to specific marketing activities", "Agency burned us twice", "Too many tools, not enough signal"],
            ),
            environmental=EnvironmentalDimension(
                load_level="high",
                decision_cycle="solution-aware",
                team_size="11-50",
                industry="B2B SaaS",
                role="VP of Marketing",
                current_pressures=["Board wants 3x pipeline in 6 months", "Sales blaming marketing for lead quality", "Competitor launched at lower price"],
            ),
            historical=HistoricalDimension(
                solution_awareness="moderate",
                brand_exposure=["HubSpot", "Salesforce", "6sense", "Bombora", "Jasper", "Copy.ai"],
                past_failures=["ABM platform with no measurable ROI", "Content agency that produced generic fluff", "3 SDR hires that didn't stick"],
                trust_anchors=["Peer recommendations from GTM Slack communities", "Revenue benchmarks and case studies", "Practitioner-authored content"],
                message_fatigue_level="high",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["pipeline velocity", "CAC payback", "ICP fit", "GTM motion", "revenue attribution", "demand gen", "intent data", "ABM"],
                jargon_to_avoid=["synergy", "disruptive", "leverage", "game-changer", "unlock value", "robust solution"],
                preferred_communication_style="direct",
                content_formats_trusted=["short punchy bullets", "data benchmarks", "peer case studies", "ROI calculators"],
            ),
        ),
    ),

    LibraryICP(
        id="preset-saas-founder-seed",
        vertical="saas",
        tags=["b2b", "saas", "founder", "seed", "early-stage", "outbound"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-saas-founder-seed",
            name="B2B SaaS Founder at Seed Stage",
            description="A technical co-founder doing founder-led sales at a seed-stage B2B SaaS company. Burning runway on GTM experiments, has no dedicated marketer, and needs to find ICP signal before next raise.",
            psychographic=PsychographicDimension(
                primary_ambitions=["Find PMF before runway runs out", "Land 10 reference customers", "Build something investors will call inevitable"],
                core_fears=["Burning runway on the wrong GTM hypothesis", "Writing cold outbound that gets ignored", "Missing the window to raise Series A"],
                identity_statements=["I'm a builder first", "I move fast and break assumptions", "I'm capital-efficient by necessity"],
                values=["speed", "signal over noise", "capital efficiency"],
                pain_points=["No marketing budget or team", "Don't know if reply rate is message or ICP problem", "Spending 20hrs/week on outreach with 1% reply rate"],
            ),
            environmental=EnvironmentalDimension(
                load_level="overwhelmed",
                decision_cycle="problem-aware",
                team_size="2-10",
                industry="B2B SaaS",
                role="Founder / CEO",
                current_pressures=["18 months of runway left", "Investors asking for traction metrics", "Doing sales + product + recruiting simultaneously"],
            ),
            historical=HistoricalDimension(
                solution_awareness="basic",
                brand_exposure=["Apollo", "LinkedIn Sales Navigator", "ChatGPT", "Clay", "Instantly"],
                past_failures=["Tried ChatGPT for copy - generic results", "Manual outreach with no system", "Early agency hire that burned $15K with no results"],
                trust_anchors=["Founder communities (YC, Indie Hackers)", "Practitioner Twitter/LinkedIn", "Direct peer referrals"],
                message_fatigue_level="medium",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["PMF", "cold outbound", "reply rate", "ICP hypothesis", "runway", "founder-led sales", "signal", "conversion"],
                jargon_to_avoid=["enterprise solution", "scalable platform", "best-in-class", "leverage synergies"],
                preferred_communication_style="peer-to-peer",
                content_formats_trusted=["short direct messages", "specific numbers", "founder-to-founder case studies"],
            ),
        ),
    ),

    LibraryICP(
        id="preset-saas-sdr-manager",
        vertical="saas",
        tags=["b2b", "saas", "sales", "sdr", "outbound", "sequences"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-saas-sdr-manager",
            name="SDR Manager at Mid-Market SaaS",
            description="Head of Sales Development at a 200-person B2B SaaS company. Manages 8 SDRs, owns sequence strategy, and is judged on booked meetings per rep. Skeptical of AI tools that can't show data.",
            psychographic=PsychographicDimension(
                primary_ambitions=["Scale top-rep performance across the whole team", "Hit meeting quota without adding headcount", "Build sequences that survive ICP shifts"],
                core_fears=["Reps using mediocre sequences that burn the list", "Low book rate embarrassing them to the CRO", "Top rep quitting over bad tooling"],
                identity_statements=["I build systems that scale", "I'm accountable for rep performance", "I won't recommend tools I can't defend with data"],
                values=["repeatability", "measurability", "team enablement"],
                pain_points=["10K contacts loaded into a sequence with 0.8% reply rate", "Can't tell if it's the message, the ICP, or the timing", "Reps each doing their own thing with no consistency"],
            ),
            environmental=EnvironmentalDimension(
                load_level="high",
                decision_cycle="vendor-evaluating",
                team_size="51-200",
                industry="B2B SaaS",
                role="Head of Sales Development",
                current_pressures=["CRO wants 15% more pipeline this quarter", "Ramp time for new SDRs is 90+ days", "Sequence A/B tests take 6 weeks to read"],
            ),
            historical=HistoricalDimension(
                solution_awareness="expert",
                brand_exposure=["Outreach", "SalesLoft", "Lavender", "Smartlead", "Gong", "ZoomInfo", "Clay"],
                past_failures=["AI writing tool that made sequences sound robotic", "Persona tool with no ROI tracking", "Expensive sequence consultant who recommended generic advice"],
                trust_anchors=["Hard data (reply rates, book rates, conversion)", "Peer SDR managers in RevOps/Sales communities", "Vendor case studies with comparable company size"],
                message_fatigue_level="high",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["sequence", "reply rate", "book rate", "cadence", "talk track", "persona", "ICP", "connect rate", "step", "touch"],
                jargon_to_avoid=["AI-powered", "revolutionary", "game-changing", "next-generation"],
                preferred_communication_style="data-driven",
                content_formats_trusted=["benchmarks", "A/B test results", "before/after sequence metrics", "peer case studies"],
            ),
        ),
    ),

    # ── E-Commerce ──────────────────────────────────────────────────────────

    LibraryICP(
        id="preset-ecom-dtc-founder",
        vertical="ecommerce",
        tags=["dtc", "ecommerce", "founder", "ads", "meta", "growth"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-ecom-dtc-founder",
            name="DTC Brand Founder (Post-iOS 14)",
            description="Founder of a direct-to-consumer brand doing $2M-$8M ARR. Heavily reliant on Meta/Instagram ads, hit hard by iOS 14 attribution changes, and obsessively focused on CAC and ROAS.",
            psychographic=PsychographicDimension(
                primary_ambitions=["Hit $10M ARR profitably", "Crack paid social attribution post-iOS 14", "Build a brand that doesn't depend on one channel"],
                core_fears=["CAC keeps climbing while ROAS drops", "One iOS update kills the business model", "Running out of creative that converts"],
                identity_statements=["I built this from nothing", "I obsess over unit economics", "I move fast and test constantly"],
                values=["profitability", "creative excellence", "speed"],
                pain_points=["Can't tell which creative variation is driving purchases", "Customer acquisition cost up 40% since iOS 14", "Creative team producing content but not sure what lands"],
            ),
            environmental=EnvironmentalDimension(
                load_level="high",
                decision_cycle="solution-aware",
                team_size="2-10",
                industry="E-Commerce / DTC",
                role="Founder / CEO",
                current_pressures=["Q4 planning requires major ad budget decisions", "Investor wants path to profitability", "Competition flooding the same ad placements"],
            ),
            historical=HistoricalDimension(
                solution_awareness="moderate",
                brand_exposure=["Klaviyo", "Triple Whale", "Northbeam", "AdCreative.ai", "Motion", "Rockerbox"],
                past_failures=["Attribution tool that didn't agree with Meta numbers", "Creative agency that didn't understand DTC", "Influencer campaigns with zero tracked ROI"],
                trust_anchors=["DTC founder communities (DTC Pod, Slack groups)", "ROAS and CAC benchmarks from peers", "Founders who've hit $10M+ sharing actual numbers"],
                message_fatigue_level="high",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["ROAS", "CAC", "LTV", "MER", "blended CAC", "creative fatigue", "ad creative", "Meta", "iOS 14", "first-party data", "AOV"],
                jargon_to_avoid=["omnichannel", "360-degree", "integrated marketing solution", "brand awareness"],
                preferred_communication_style="direct",
                content_formats_trusted=["specific ROAS/CAC numbers", "before/after creative tests", "founder case studies"],
            ),
        ),
    ),

    LibraryICP(
        id="preset-ecom-head-of-growth",
        vertical="ecommerce",
        tags=["ecommerce", "growth", "email", "retention", "lifecycle"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-ecom-head-of-growth",
            name="Head of Growth at E-Commerce Scale-Up",
            description="Growth lead at an e-commerce brand doing $15M-$50M ARR. Owns email/SMS, paid acquisition, and retention. Reporting to CEO with pressure to improve LTV:CAC while scaling profitably.",
            psychographic=PsychographicDimension(
                primary_ambitions=["Improve LTV:CAC ratio to 3:1+", "Build lifecycle programs that reduce churn", "Own the full funnel from acquisition to retention"],
                core_fears=["Churn eating into new customer gains", "Rising CPMs making growth unprofitable", "CEO asking 'what's driving this' and not having an answer"],
                identity_statements=["I'm a systems thinker", "I own the full funnel", "I live in the data"],
                values=["attribution clarity", "retention over acquisition", "experimentation"],
                pain_points=["Email open rates declining since MPP", "Can't connect ad spend to LTV cohorts", "Lifecycle flows built in 2021 and never updated"],
            ),
            environmental=EnvironmentalDimension(
                load_level="high",
                decision_cycle="vendor-evaluating",
                team_size="11-50",
                industry="E-Commerce",
                role="Head of Growth",
                current_pressures=["Board wants profitable growth, not just revenue", "New Klaviyo pricing making team re-evaluate stack", "Q2 retention numbers need to improve before board review"],
            ),
            historical=HistoricalDimension(
                solution_awareness="expert",
                brand_exposure=["Klaviyo", "Attentive", "Postscript", "Yotpo", "Rebuy", "LoyaltyLion", "Gorgias"],
                past_failures=["Lifecycle vendor who promised results and delivered generic flows", "A/B testing tool that was too slow to read significance", "Email deliverability crisis from bad list hygiene"],
                trust_anchors=["Klaviyo benchmarks", "E-commerce operator communities", "Peer retention strategies from comparable brands"],
                message_fatigue_level="high",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["LTV", "retention", "cohort", "churn", "lifecycle", "win-back", "post-purchase", "MPP", "deliverability", "segmentation", "flow"],
                jargon_to_avoid=["revolutionary platform", "best-in-class", "seamless integration"],
                preferred_communication_style="data-driven",
                content_formats_trusted=["retention benchmarks", "A/B test results", "cohort analysis", "case studies with comparable GMV"],
            ),
        ),
    ),

    # ── B2B Enterprise ──────────────────────────────────────────────────────

    LibraryICP(
        id="preset-enterprise-ciso",
        vertical="b2b_enterprise",
        tags=["enterprise", "security", "ciso", "compliance", "risk"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-enterprise-ciso",
            name="CISO at 1000+ Employee Enterprise",
            description="Chief Information Security Officer at a financial services or healthcare enterprise. Owns security posture, compliance, and vendor risk. Measured on zero breaches and audit pass rates, not speed.",
            psychographic=PsychographicDimension(
                primary_ambitions=["Zero reportable breaches on their watch", "Pass the next SOC 2 / ISO 27001 audit cleanly", "Build a security program that scales with the business"],
                core_fears=["A breach making front-page news", "Vendor introduced into the supply chain that creates liability", "Board losing confidence in security posture"],
                identity_statements=["I'm the last line of defense", "I'm accountable when things go wrong", "I don't move fast - I move right"],
                values=["risk reduction", "compliance", "vendor accountability", "zero trust"],
                pain_points=["Too many point solutions creating alert fatigue", "Shadow IT from business units bypassing procurement", "Can't get budget without a breach to point to"],
            ),
            environmental=EnvironmentalDimension(
                load_level="high",
                decision_cycle="vendor-evaluating",
                team_size="200+",
                industry="Financial Services / Healthcare Enterprise",
                role="CISO",
                current_pressures=["SOC 2 audit in 90 days", "Board just approved security budget after industry breach", "New CISA/FedRAMP requirements taking effect"],
            ),
            historical=HistoricalDimension(
                solution_awareness="expert",
                brand_exposure=["CrowdStrike", "Palo Alto Networks", "Okta", "Splunk", "SentinelOne", "Zscaler", "Wiz"],
                past_failures=["Vendor that promised coverage but couldn't handle our environment", "Implementation that took 18 months instead of 3", "Tool that created more alert noise than signal"],
                trust_anchors=["Gartner Magic Quadrant", "CISO peer network referrals", "Third-party penetration test results", "Industry analyst reports"],
                message_fatigue_level="numb",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["zero trust", "lateral movement", "attack surface", "posture management", "SOC 2", "SOC", "SIEM", "EDR", "CSPM", "blast radius", "least privilege"],
                jargon_to_avoid=["game-changing", "revolutionary", "AI-powered magic", "set and forget"],
                preferred_communication_style="formal",
                content_formats_trusted=["third-party audit results", "Gartner/Forrester positioning", "CISO peer case studies", "technical architecture reviews"],
            ),
        ),
    ),

    LibraryICP(
        id="preset-enterprise-vp-ops",
        vertical="b2b_enterprise",
        tags=["enterprise", "operations", "procurement", "process", "efficiency"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-enterprise-vp-ops",
            name="VP Operations at Enterprise (1000+ Employees)",
            description="VP of Operations at a large enterprise overseeing supply chain, vendor management, and process efficiency. Measured on cost reduction and SLA compliance. Allergic to change without ROI proof.",
            psychographic=PsychographicDimension(
                primary_ambitions=["Reduce operational costs 15% YoY", "Improve SLA compliance across vendors", "Eliminate manual processes that create human error"],
                core_fears=["A process failure causing a downstream customer SLA miss", "Implementing change that disrupts current operations", "Being unable to justify ROI to CFO"],
                identity_statements=["I keep the machine running", "I measure everything", "I don't change what works without proof"],
                values=["reliability", "measurability", "continuous improvement", "vendor accountability"],
                pain_points=["Too many manual approval steps slowing procurement", "Vendor data living in 5 different systems", "Can't get reliable SLA data without manual reporting"],
            ),
            environmental=EnvironmentalDimension(
                load_level="medium",
                decision_cycle="solution-aware",
                team_size="200+",
                industry="Enterprise / Manufacturing / Logistics",
                role="VP of Operations",
                current_pressures=["CFO mandate: 10% cost reduction this fiscal year", "Post-merger integration creating process chaos", "New ISO 9001 audit requiring documented process compliance"],
            ),
            historical=HistoricalDimension(
                solution_awareness="moderate",
                brand_exposure=["SAP", "Oracle", "ServiceNow", "Coupa", "Ariba", "Monday.com"],
                past_failures=["ERP implementation that went 2x over budget", "Automation tool that required more manual oversight than the process it replaced", "Vendor that overpromised and underdelivered post-contract"],
                trust_anchors=["ROI case studies from comparable enterprises", "Gartner peer insights", "References from known enterprises in similar verticals"],
                message_fatigue_level="medium",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["SLA", "KPI", "ROI", "TCO", "process improvement", "workflow automation", "vendor consolidation", "cycle time", "audit trail", "compliance"],
                jargon_to_avoid=["AI magic", "disruptive", "revolutionary change", "move fast"],
                preferred_communication_style="formal",
                content_formats_trusted=["TCO analysis", "ROI calculators", "enterprise reference customers", "implementation timelines"],
            ),
        ),
    ),

    # ── Developer Tools ──────────────────────────────────────────────────────

    LibraryICP(
        id="preset-devtools-senior-engineer",
        vertical="developer_tools",
        tags=["devtools", "engineering", "senior-engineer", "productivity", "dx"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-devtools-senior-engineer",
            name="Senior Software Engineer (Tooling-Aware)",
            description="A senior or staff engineer at a 100-500 person tech company. Evaluates developer tools for their team, cares deeply about DX, and will trash a product in Slack if it feels like bloatware.",
            psychographic=PsychographicDimension(
                primary_ambitions=["Ship faster without introducing tech debt", "Make the team 10x more productive", "Be known as the engineer who finds the right tools"],
                core_fears=["Adopting a tool that slows the team down", "Lock-in to a vendor that doesn't maintain quality", "Being the person who recommended something embarrassing"],
                identity_statements=["I have high standards for tooling", "I can smell a sales pitch from a mile away", "I advocate for my team"],
                values=["simplicity", "performance", "developer experience", "open source when possible"],
                pain_points=["Tools with beautiful demos but terrible real-world performance", "Forced to use enterprise software designed for managers not engineers", "Documentation that's outdated or doesn't show real examples"],
            ),
            environmental=EnvironmentalDimension(
                load_level="medium",
                decision_cycle="problem-aware",
                team_size="51-200",
                industry="Tech / SaaS",
                role="Senior / Staff Software Engineer",
                current_pressures=["Sprint velocity declining due to tooling friction", "Platform team evaluating new observability stack", "Leadership pushing for faster release cycles"],
            ),
            historical=HistoricalDimension(
                solution_awareness="expert",
                brand_exposure=["GitHub", "Datadog", "Sentry", "Linear", "Notion", "Vercel", "Terraform", "PagerDuty"],
                past_failures=["Expensive enterprise tool with a 6-month implementation", "AI code tool that hallucinated and made things worse", "Vendor with great sales pitch and terrible post-sale support"],
                trust_anchors=["GitHub stars and community adoption", "HackerNews threads and engineering blogs", "Personal recommendation from trusted engineers"],
                message_fatigue_level="high",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["DX", "developer experience", "latency", "observability", "CI/CD", "SLO", "p99", "incident", "on-call", "open source", "CLI", "SDK"],
                jargon_to_avoid=["enterprise-grade", "seamless", "future-proof", "scalable solution", "thought leadership"],
                preferred_communication_style="direct",
                content_formats_trusted=["code examples", "GitHub repos", "benchmark data", "engineering blog posts", "CLI demos"],
            ),
        ),
    ),

    LibraryICP(
        id="preset-devtools-vp-engineering",
        vertical="developer_tools",
        tags=["devtools", "engineering", "vp-engineering", "platform", "budget"],
        is_preset=True,
        created_at="2026-01-01T00:00:00Z",
        profile=ICPProfile(
            id="preset-devtools-vp-engineering",
            name="VP Engineering at Growth-Stage Tech Company",
            description="VP Engineering at a 100-500 person tech company. Manages platform decisions, engineering budget, and engineering manager chain. Balances team productivity, infra cost, and hiring bar.",
            psychographic=PsychographicDimension(
                primary_ambitions=["Double engineering output without doubling headcount", "Reduce time-to-ship for new features", "Build an engineering org that attracts top talent"],
                core_fears=["Outages caused by tooling gaps", "Team churn because of bad developer experience", "Technical debt slowing velocity and threatening roadmap"],
                identity_statements=["I protect engineering from organizational chaos", "I'm accountable for shipping quality", "I think in systems and leverage points"],
                values=["leverage", "reliability", "developer happiness", "measurable velocity"],
                pain_points=["Incident response taking engineers off roadmap work", "Onboarding new engineers takes 6+ weeks", "Can't get budget for tooling unless there's an incident first"],
            ),
            environmental=EnvironmentalDimension(
                load_level="high",
                decision_cycle="solution-aware",
                team_size="51-200",
                industry="Tech / SaaS",
                role="VP of Engineering",
                current_pressures=["Board wants features shipped 30% faster", "Upcoming Series C due diligence requires clean tech stack story", "3 senior engineers just left citing tooling frustrations"],
            ),
            historical=HistoricalDimension(
                solution_awareness="expert",
                brand_exposure=["Datadog", "LaunchDarkly", "PagerDuty", "GitHub Enterprise", "Terraform", "AWS", "Linear"],
                past_failures=["Platform migration that consumed two quarters", "Vendor with 99.9% SLA that was down during Black Friday", "Tool that the team adopted then quietly abandoned"],
                trust_anchors=["Engineering peer network (VP Eng Slack groups)", "Staff engineer recommendations", "Companies they respect using the same tool"],
                message_fatigue_level="high",
            ),
            semantic=SemanticDimension(
                tribal_vocabulary=["velocity", "toil", "tech debt", "incident", "DORA metrics", "mean time to recovery", "feature flags", "observability", "on-call burden", "deployment frequency"],
                jargon_to_avoid=["enterprise solution", "synergize", "future-proof", "digital transformation"],
                preferred_communication_style="direct",
                content_formats_trusted=["DORA benchmark data", "engineering case studies", "ROI framed as eng hours saved", "peer VP testimonials"],
            ),
        ),
    ),
]

# Build a lookup dict for O(1) access by id
_PRESET_MAP = {p.id: p for p in PRESET_ICPS}


# ── Public API ────────────────────────────────────────────────────────────────

def list_library(vertical: str | None = None, tags: list[str] | None = None) -> list[LibraryICP]:
    """Return all ICPs (presets + user-saved), optionally filtered."""
    all_icps: list[LibraryICP] = list(PRESET_ICPS)

    # Append user-saved ICPs from disk
    saved_raw = load_list(_LIBRARY_FILE)
    for raw in saved_raw:
        try:
            all_icps.append(LibraryICP(**raw))
        except Exception:
            pass

    if vertical:
        all_icps = [i for i in all_icps if i.vertical == vertical]
    if tags:
        tag_set = set(tags)
        all_icps = [i for i in all_icps if tag_set.intersection(set(i.tags))]

    return all_icps


def get_library_icp(icp_id: str) -> LibraryICP | None:
    """Get a single ICP by id."""
    if icp_id in _PRESET_MAP:
        return _PRESET_MAP[icp_id]
    saved_raw = load_list(_LIBRARY_FILE)
    for raw in saved_raw:
        if raw.get("id") == icp_id:
            return LibraryICP(**raw)
    return None


def save_to_library(req: SaveICPRequest) -> LibraryICP:
    """Save a user-provided ICP to the shared library."""
    saved = load_list(_LIBRARY_FILE)
    new_id = f"custom-{uuid.uuid4().hex[:8]}"
    req.profile.id = new_id
    entry = LibraryICP(
        id=new_id,
        vertical=req.vertical,
        tags=req.tags,
        is_preset=False,
        created_at=datetime.now(timezone.utc).isoformat(),
        profile=req.profile,
    )
    saved.append(entry.model_dump())
    save_list(_LIBRARY_FILE, saved)
    return entry


def delete_from_library(icp_id: str) -> bool:
    """Delete a user-saved ICP. Returns False if not found or is a preset."""
    if icp_id in _PRESET_MAP:
        return False
    saved = load_list(_LIBRARY_FILE)
    new_saved = [r for r in saved if r.get("id") != icp_id]
    if len(new_saved) == len(saved):
        return False
    save_list(_LIBRARY_FILE, new_saved)
    return True
