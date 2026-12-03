"""
Integration export engine.

Converts Numi ICP profiles and scoring results into formats compatible with
HubSpot, Outreach, and Apollo for direct import into outbound tooling.
"""

from ..models.icp import ICPProfile
from ..models.scoring import ScoringResponse


def to_hubspot_contact_properties(icp: ICPProfile) -> dict:
    """
    Export ICP as HubSpot custom contact properties payload.

    Maps ICP dimensions to HubSpot-compatible property names for use
    in contact enrichment, list segmentation, and personalization tokens.
    """
    env = icp.environmental
    psych = icp.psychographic
    hist = icp.historical
    sem = icp.semantic

    return {
        "numi_icp_name": icp.name,
        "numi_icp_id": icp.id or "",
        "numi_icp_description": icp.description or "",
        # Environmental
        "numi_role": env.role or "",
        "numi_industry": env.industry or "",
        "numi_team_size": env.team_size or "",
        "numi_decision_cycle": env.decision_cycle,
        "numi_load_level": env.load_level,
        "numi_current_pressures": "; ".join(env.current_pressures),
        # Psychographic
        "numi_primary_ambitions": "; ".join(psych.primary_ambitions),
        "numi_core_fears": "; ".join(psych.core_fears),
        "numi_pain_points": "; ".join(psych.pain_points),
        "numi_values": "; ".join(psych.values),
        # Historical
        "numi_solution_awareness": hist.solution_awareness,
        "numi_message_fatigue": hist.message_fatigue_level,
        "numi_trust_anchors": "; ".join(hist.trust_anchors),
        "numi_past_failures": "; ".join(hist.past_failures),
        # Semantic
        "numi_tribal_vocabulary": "; ".join(sem.tribal_vocabulary),
        "numi_jargon_to_avoid": "; ".join(sem.jargon_to_avoid),
        "numi_comm_style": sem.preferred_communication_style,
        "numi_content_formats": "; ".join(sem.content_formats_trusted),
    }


def to_outreach_prospect_fields(icp: ICPProfile, poa_result: ScoringResponse | None = None) -> dict:
    """
    Export ICP (and optional scoring result) as Outreach custom prospect fields.

    Useful for populating Outreach sequence personalization variables.
    """
    env = icp.environmental
    psych = icp.psychographic
    sem = icp.semantic

    fields: dict = {
        "customField1": icp.name,                                    # ICP Name
        "customField2": env.role or "",                              # Role
        "customField3": env.industry or "",                          # Industry
        "customField4": env.decision_cycle,                          # Decision Stage
        "customField5": env.load_level,                              # Load Level
        "customField6": psych.core_fears[0] if psych.core_fears else "",          # Primary Fear
        "customField7": psych.primary_ambitions[0] if psych.primary_ambitions else "",  # Primary Ambition
        "customField8": "; ".join(sem.tribal_vocabulary[:5]),         # Key Vocabulary
        "customField9": sem.preferred_communication_style,           # Communication Style
        "customField10": "; ".join(psych.pain_points[:3]),           # Top Pain Points
    }

    if poa_result:
        fields["customField11"] = str(round(poa_result.poa_score, 1))  # PoA Score
        fields["customField12"] = poa_result.poa_label                  # PoA Label
        fields["customField13"] = poa_result.channel                    # Channel Scored
        fields["customField14"] = "; ".join(poa_result.top_improvements[:2])  # Top Improvements

    return {"prospectCustomFields": fields}


def to_apollo_persona(icp: ICPProfile) -> dict:
    """
    Export ICP as an Apollo persona/segment definition.

    Maps to Apollo's saved search / persona fields for list building
    and sequence personalization.
    """
    env = icp.environmental
    psych = icp.psychographic
    sem = icp.semantic

    # Apollo uses job titles and seniority for targeting
    title_keywords = []
    if env.role:
        title_keywords.append(env.role)

    # Extract seniority signals from role
    seniority = "senior"
    role_lower = (env.role or "").lower()
    if any(t in role_lower for t in ["vp", "vice president", "director"]):
        seniority = "director"
    elif any(t in role_lower for t in ["ceo", "coo", "cto", "cmo", "ciso", "chief"]):
        seniority = "c_suite"
    elif any(t in role_lower for t in ["founder", "co-founder"]):
        seniority = "founder"
    elif any(t in role_lower for t in ["manager", "head of"]):
        seniority = "manager"

    # Map team_size to Apollo employee count ranges
    headcount_map = {
        "solo": "1,1",
        "2-10": "2,10",
        "11-50": "11,50",
        "51-200": "51,200",
        "200+": "201,10000",
    }
    headcount = headcount_map.get(env.team_size or "", "")

    return {
        "persona_name": icp.name,
        "persona_description": icp.description or "",
        "targeting": {
            "job_titles": title_keywords,
            "seniority_levels": [seniority],
            "industries": [env.industry] if env.industry else [],
            "employee_count_range": headcount,
        },
        "personalization_context": {
            "decision_stage": env.decision_cycle,
            "primary_pain_point": psych.pain_points[0] if psych.pain_points else "",
            "core_fear": psych.core_fears[0] if psych.core_fears else "",
            "primary_ambition": psych.primary_ambitions[0] if psych.primary_ambitions else "",
            "tribal_vocabulary": sem.tribal_vocabulary[:5],
            "avoid_language": sem.jargon_to_avoid[:3],
            "preferred_tone": sem.preferred_communication_style,
        },
        "numi_metadata": {
            "icp_id": icp.id or "",
            "solution_awareness": icp.historical.solution_awareness,
            "message_fatigue": icp.historical.message_fatigue_level,
            "trust_anchors": icp.historical.trust_anchors,
        },
    }
