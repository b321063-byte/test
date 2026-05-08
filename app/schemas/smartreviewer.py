from pydantic import BaseModel, Field
from datetime import datetime
from typing import Optional, List, Dict, Any

class SmartReviewRequest(BaseModel):
    draft_id: str = Field(..., description="ID of the draft to review")
    
class RedlineObject(BaseModel):
    original_text:  str
    suggested_text: str
    reason:         str


class PrecedentReference(BaseModel):
    name:        str
    citation:    str
    jurisdiction: str
    relevance:   str


class Finding(BaseModel):
    finding_id:          str
    issue_type:          str
    priority:            str 
    location:            str
    description:         str
    redline:             Optional[RedlineObject] = None
    precedent_reference: Optional[PrecedentReference] = None
    # Bias mode extras
    bias_toward:   Optional[str] = None
    drafting_note: Optional[str] = None


class AutoFixItem(BaseModel):
    finding_id:     str
    issue_type:     str
    priority:       str
    location:       str
    original_text:  str
    suggested_text: str
    reason:         str


class ReviewSummary(BaseModel):
    compliance:  str
    style_guide: str
    strength:    str
    bias:        str


class ReviewReport(BaseModel):
    jurisdiction:        Optional[str]
    document_category:   Optional[str]
    total_findings:      int
    necessary_count:     int
    recommended_count:   int
    optional_count:      int
    auto_fixable_count:  int
    compliance_findings: list
    style_findings:      list
    strength_findings:   list
    bias_findings:       list


class ReviewFindings(BaseModel):
    compliance:  list
    style_guide: list
    strength:    list
    bias:        list


class SmartReviewResponse(BaseModel):
    type:               str
    summary:            ReviewSummary
    report:             ReviewReport
    findings:           ReviewFindings
    auto_fix_payload:   list
    judgement_grounded: bool
    history_grounded:   bool