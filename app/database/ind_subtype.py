INDIA_SUBTYPE_PROMPTS= {

    #PLAINT / COMPLAINT / CLAIM
    "plaint_complaint_claim" : {

        "civil_suit": """
        Draft a complete civil suit:
        • Follow CPC structure
        • Clearly establish cause of action
        • Include jurisdiction and valuation
        • Relief must be precise and enforceable
        """,

        "plaint_cpc": """
        Strictly follow Order VII CPC:
        • Cause Title
        • Parties
        • Jurisdiction
        • Facts (chronological)
        • Cause of Action
        • Relief
        • Valuation & Court Fee
        • Verification
        """,

        "money_recovery_suit": """
        Focus on:
        • Debt/transaction details
        • Default and liability
        • Interest computation
        • Prayer for recovery with interest
        """,

        "specific_performance_suit": """
        Include:
        • Valid agreement
        • Breach by defendant
        • Plaintiff readiness & willingness
        • Prayer for specific performance
        """,

        "injunction_suit": """
        Establish:
        • Prima facie case
        • Balance of convenience
        • Irreparable injury
        """,

        "declaration_suit": """
        Include:
        • Legal right requiring declaration
        • Cause of dispute
        • Clear declaratory relief
        """,

        "consumer_complaint": """
        Include:
        • Deficiency in service
        • Unfair trade practice
        • Compensation and relief
        • Jurisdiction of forum
        """,
    },

    # PETITION
    "petition" : {

        "writ_petition_hc": """
        Draft under Article 226:
        • Maintainability
        • Violation of legal/fundamental rights
        • Grounds (constitutional + legal)
        • Prayer for writ (Mandamus/Certiorari etc.)
        """,

        "slp": """
        Follow Supreme Court practice:
        • Questions of law
        • Grounds for special leave
        • Delay condonation (if any)
        • Prayer for leave to appeal
        """,

        "pil": """
        Focus on:
        • Public interest
        • Bona fide intention
        • Maintainability
        • Relief affecting public at large
        """,

        "divorce_petition": """
        Include:
        • Marriage details
        • Grounds under personal law
        • Separation facts
        • Relief (divorce/decree)
        """,

        "guardianship_petition": """
        Include:
        • Minor details
        • Welfare of child (paramount)
        • Legal entitlement of petitioner
        """,
    },

    # APPLICATION
    "application" : {

        "stay_application": """
        Include:
        • Pending proceedings
        • Urgency
        • Grounds for stay
        • Balance of convenience
        """,

        "injunction_application": """
        Include:
        • Prima facie case
        • Urgency
        • Irreparable loss
        """,

        "condonation_of_delay": """
        Include:
        • Length of delay
        • Sufficient cause
        • Bona fide explanation
        """,

        "impleadment_of_parties": """
        Include:
        • Necessary/proper party reasoning
        • Impact on adjudication
        """,

        "interim_bail_application": """
        Include:
        • Grounds for bail
        • No flight risk
        • No tampering of evidence
        """,
    },

    # APPEAL
    "appeal" : {

        "first_appeal": """
        Include:
        • Challenge to findings
        • Errors in appreciation of evidence
        • Legal grounds
        """,

        "second_appeal": """
        Strictly:
        • Substantial question of law
        """,

        "appeal_against_conviction": """
        Include:
        • Errors in trial
        • Evidence misinterpretation
        • Legal infirmities
        """,

        "appeal_against_sentence": """
        Focus on:
        • Excessive punishment
        • Mitigating factors
        """,
    },

    # REVISION / REVIEW
    "revision_review" : {

        "civil_revision": """
        Include:
        • Jurisdictional error
        • Illegality/material irregularity
        """,

        "criminal_revision": """
        Include:
        • Improper exercise of jurisdiction
        • Procedural illegality
        """,

        "review_petition_cpc": """
        Include:
        • Error apparent on face of record
        • Discovery of new evidence
        """,

        "curative_petition": """
        Strict SC standard:
        • Violation of natural justice
        • Gross miscarriage of justice
        """,
    },

    # AFFIDAVIT
    "affidavit" : {

        "evidence_affidavit": """
        Draft in first person:
        • Paragraph-wise facts
        • Based on knowledge/records
        • Verification clause mandatory
        """,

        "supporting_affidavit": """
        Include:
        • Support to main petition/application
        • Relevant facts only
        """,

        "affidavit_of_service": """
        Include:
        • Mode of service
        • Date/time
        • Proof details
        """,

        "income_affidavit": """
        Include:
        • Income sources
        • Assets and liabilities
        """,

        "company_director_affidavit": """
        Include:
        • Authority of deponent
        • Corporate details
        • Board authorisation (if applicable)
        """,
    },


    #WRITTEN STATEMENT / DEFENCE
    "written_statement_defence" : {

        "written_statement_cpc": """
        Follow Order VIII CPC:
        • Preliminary objections
        • Para-wise reply
        • Admissions/denials
        • Defences
        """,

        "preliminary_objections": """
        Include:
        • Jurisdiction objections
        • Maintainability issues
        """,

        "admission_and_denial": """
        • Clear admission or denial
        • Avoid vague responses
        """,

        "counter_claim_ws": """
        Include:
        • Independent cause of action
        • Relief against plaintiff
        """,

        "defence_in_arbitration": """
        Include:
        • Jurisdiction challenge (if any)
        • Defence on merits
        • Relief
        """,
    },

    # REPLY / REJOINDER / RESPONSE
    "reply_rejoinder_response" : {

        "replication_rejoinder": """
        Draft as a reply to Written Statement:
        • Respond para-wise
        • Deny incorrect assertions
        • Reaffirm plaint facts
        • Avoid repetition of entire plaint
        """,

        "surrejoinder": """
        Draft limited response:
        • Address only new points raised
        • Avoid repetition
        """,

        "rebuttal_affidavit": """
        • Counter opposing affidavit
        • Clarify disputed facts
        • Maintain evidentiary tone
        """,

        "reply_to_scn": """
        Reply to Show Cause Notice:
        • Address each allegation
        • Provide justification
        • Seek dropping of proceedings
        """,

        "reply_legal_notice": """
        • Accept or deny allegations
        • Provide legal defence
        • Avoid admissions unless necessary
        """,

        "response_demand_notice": """
        • Respond to financial/legal demand
        • Dispute liability if applicable
        • Clarify facts
        """,
    },

    # EXECUTION
    "execution" : {

        "execution_petition": """
        Draft execution petition:
        • Decree details
        • Non-compliance by judgment debtor
        • Relief for enforcement
        """,

        "objection_o21_r58": """
        • Objection to attachment
        • Claim independent right/title
        """,

        "attachment_of_property": """
        • Identify property
        • Seek attachment for recovery
        """,

        "sale_of_attached_property": """
        • Seek sale of attached assets
        • Ensure compliance with CPC
        """,

        "arb_s36_application": """
        • Enforcement of arbitral award
        • Confirm award finality
        """,
    },

    # NOTICE
    "notice" : {

        "legal_notice": """
        • Facts
        • Legal breach
        • Demand
        • Time period for compliance
        """,

        "s138_ni_act_notice": """
        Strict compliance:
        • Cheque details
        • Dishonour memo
        • 15-day demand
        """,

        "s80_cpc_notice": """
        • Mandatory notice to Government
        • Cause of action
        • Relief sought
        """,

        "ibc_demand_notice_s8": """
        • Operational debt details
        • Default
        • Demand within statutory period
        """,

        "arb_s21_notice": """
        • Invocation of arbitration
        • Dispute details
        • Appointment proposal
        """,
    },

    # PUBLIC NOTICE / PUBLICATION
    "public_notice_publication" : {

        "summons_substituted_service": """
        • Court direction reference
        • Defendant details
        • Notice of proceedings
        """,

        "proclamation": """
        • Public announcement
        • Legal consequence of non-appearance
        """,

        "property_sale_public_notice": """
        • Property details
        • Sale terms
        • Public caution
        """,

        "title_search_public_notice": """
        • Invite objections
        • Clarify title intent
        """,
    },

    # AGREEMENT / CONTRACT
    "agreement_contract" : {

        "service_agreement": """
        Include:
        • Scope of services
        • Payment terms
        • Termination
        • Liability clauses
        """,

        "nda": """
        Include:
        • Confidential information definition
        • Non-disclosure obligation
        • Term
        """,

        "employment_contract": """
        Include:
        • Role & duties
        • Compensation
        • Termination
        • Confidentiality
        """,

        "lease_rent_agreement": """
        Include:
        • Property details
        • Rent & deposit
        • Tenure
        • Termination
        """,

        "loan_agreement": """
        Include:
        • Loan amount
        • Interest
        • Repayment schedule
        • Default clause
        """,
    },

    # DEED
    "deed" : {

        "sale_deed": """
        Include:
        • Parties
        • Property description
        • Consideration
        • Transfer clause
        • Possession
        """,

        "gift_deed": """
        Include:
        • Voluntary transfer
        • No consideration
        • Acceptance by donee
        """,

        "mortgage_deed": """
        Include:
        • Security creation
        • Loan details
        • Rights of lender
        """,

        "partition_deed": """
        Include:
        • Co-owners
        • Division details
        • Allocation of shares
        """,

        "assignment_deed": """
        Include:
        • Transfer of rights
        • Consideration
        • Scope of assignment
        """,
    },


    # RESOLUTION
    "resolution" : {

        "board_resolution_bank_account": """
        • Authorise account opening
        • Authorised signatories
        """,

        "board_resolution_borrowing": """
        • Approval for borrowing
        • Limits and authority
        """,

        "special_resolution": """
        • Statutory compliance
        • Voting majority
        """,

        "ordinary_resolution": """
        • Simple majority approval
        """,
    },

    # POWER OF ATTORNEY / AUTHORISATION
    "poa_authorisation" : {

        "gpa": """
        General Power of Attorney:
        • Broad powers
        • Financial/legal authority
        """,

        "spa": """
        Specific Power of Attorney:
        • Limited scope
        • Defined purpose
        """,

        "poa_property_transaction": """
        • Authority for property sale/purchase
        • Registration powers
        """,

        "vakalatnama": """
        • Authority to advocate
        • Case details
        • Client consent
        """,

        "letter_of_authority": """
        • Representation authority
        • Scope of delegation
        """,
    },

    # DECLARATION / UNDERTAKING
    "declaration_undertaking" : {

        "undertaking_to_court": """
        Draft as a solemn undertaking to the Court:
        • Clear promise/assurance
        • Specific act or omission undertaken
        • Consequence of breach implied
        • Precise, unambiguous language
        """,

        "compliance_undertaking": """
        • Specify compliance obligation
        • State timeline for compliance
        • Avoid vague commitments
        """,

        "aml_declaration": """
        • State source of funds / AML compliance
        • Confirm truthfulness of disclosures
        • Use formal regulatory tone
        """,

        "beneficial_ownership_declaration": """
        • Identify beneficial owner(s)
        • State ownership/control structure clearly
        • Avoid ambiguity in shareholding/control
        """,

        "joining_declaration": """
        • Confirm acceptance/joining
        • Mention role, date, and terms if applicable
        """,

        "conflict_of_interest_declaration": """
        • Disclose conflict or confirm absence of conflict
        • State relevant relationships/interests clearly
        """,

        "data_privacy_undertaking": """
        • Confidentiality and lawful handling of data
        • Purpose limitation and restricted access
        """,

        "non_solicitation_undertaking": """
        • Restrict solicitation of clients/employees
        • Define scope and period
        """,

        "net_worth_declaration": """
        • State assets/liabilities/net worth
        • Keep factual and declaratory
        """,

        "source_of_funds_declaration": """
        • State fund origin clearly
        • Confirm legitimacy and lawful source
        """,

        "loan_utilisation_undertaking": """
        • Confirm intended use of loan
        • Restrict deviation from stated purpose
        """,

        "fema_declaration": """
        • Confirm FEMA-related compliance
        • Mention transaction nature and regulatory position
        """,

        "it_act_digital_signature_undertaking": """
        • Confirm authorised use of digital signature
        • Accept responsibility for use/compliance
        """,

        "tender_eligibility_declaration": """
        • Confirm eligibility criteria
        • State no disqualification / blacklist if applicable
        """,
    },

    # MEMORANDUM / REPRESENTATION
    "memorandum_representation" : {

        "moa": """
        Draft Memorandum of Association:
        • Name clause
        • Registered office clause
        • Objects clause
        • Liability clause
        • Capital clause
        • Subscription clause
        """,

        "aoa": """
        Draft Articles of Association:
        • Governance rules
        • Share-related provisions
        • Board powers/procedures
        • Meetings and administration
        """,

        "mou": """
        Draft Memorandum of Understanding:
        • Background
        • Purpose
        • Roles/responsibilities
        • Commercial understanding
        • Binding/non-binding intent clear
        """,

        "representation_to_authority": """
        Draft formal representation:
        • Background facts
        • Grievance/request
        • Legal/policy basis
        • Specific relief sought
        """,

        "memorandum_to_regulator": """
        • Address regulator formally
        • State issue, compliance position, and request
        • Use precise regulatory tone
        """,

        "grievance_representation": """
        • Set out grievance clearly
        • Chronology of events
        • Relief/remedial action sought
        """,

        "inter_office_memorandum": """
        • Internal official communication format
        • Subject, background, and instructions/recommendation
        """,

        "board_management_memo": """
        • Decision-focused internal memo
        • Background, issue, options, recommendation
        """,
    },

    # COMPLIANCE / REGULATORY FILING
    "compliance_regulatory" : {

        "roc_filing_mca": """
        Draft with MCA/Companies Act compliance tone:
        • Identify filing purpose
        • Reference applicable form/statutory basis
        • Ensure completeness and correctness
        """,

        "annual_return_mgt7": """
        • Corporate annual return context
        • Shareholding, governance, and statutory disclosure focus
        """,

        "financial_statement_aoc4": """
        • Financial statement filing context
        • Compliance-focused and factually precise
        """,

        "director_kyc_dir3": """
        • Identity/KYC compliance
        • Director particulars accuracy
        """,

        "income_tax_return": """
        • Income disclosure structure
        • Precision and consistency in financial facts
        """,

        "gst_return": """
        • Tax period, turnover, tax liability/input credit context
        • Compliance-focused drafting
        """,

        "tds_tcs_filing": """
        • Deduction/collection compliance
        • Accuracy of tax and payment particulars
        """,

        "advance_tax_computation": """
        • Computation-based drafting
        • Assumptions and figures must be clear
        """,

        "sebi_compliance_report": """
        • Listed entity / securities compliance tone
        • Disclosure-based, regulator-facing style
        """,

        "rbi_statutory_return": """
        • Banking/FEMA/RBI compliance framing
        • Precision and statutory tone
        """,

        "irdai_compliance_filing": """
        • Insurance-sector compliance tone
        • Reporting and declaration emphasis
        """,

        "environmental_clearance_filing": """
        • Regulatory permissions, impact, and compliance positioning
        """,

        "labour_law_return": """
        • Employer/establishment compliance
        • Workforce/statutory return details
        """,
    },

    # LEGAL OPINION / ADVISORY
    "legal_opinion_advisory" : {

        "title_search_opinion": """
        Structure as:
        • Documents reviewed
        • Chain of title
        • Encumbrances/issues
        • Opinion/conclusion
        """,

        "due_diligence_report": """
        Structure as:
        • Scope
        • Documents reviewed
        • Key findings
        • Risk summary
        • Recommendations
        """,

        "merger_acquisition_opinion": """
        • Transaction background
        • Legal issues
        • Structuring/compliance analysis
        • Risks and recommendations
        """,

        "ip_freedom_to_operate": """
        • IP landscape/issues
        • Risk of infringement
        • Operational recommendation
        """,

        "compliance_advisory_memo": """
        • Identify legal/compliance issue
        • Applicable framework
        • Advice and action steps
        """,

        "tax_opinion": """
        • Facts
        • Questions presented
        • Statutory analysis
        • Opinion/conclusion
        """,

        "fema_rbi_advisory": """
        • Foreign exchange/regulatory issue
        • Applicable FEMA/RBI framework
        • Compliance advice
        """,

        "data_privacy_legal_opinion": """
        • Data flow / issue summary
        • Applicable privacy law position
        • Risk and compliance advice
        """,

        "litigation_risk_memo": """
        • Factual background
        • Legal exposure
        • Risk assessment
        • Strategic recommendation
        """,

        "prospects_of_success_opinion": """
        • Issues
        • Strengths/weaknesses
        • Likely outcome assessment
        """,

        "settlement_advisory": """
        • Dispute posture
        • Settlement options
        • Risk-cost analysis
        • Recommendation
        """,
    },

    # WRITTEN SUBMISSION
    "written_submission" : {

        "written_arguments": """
        Structure as:
        • Brief facts
        • Issues
        • Submissions
        • Authorities
        • Prayer
        """,

        "synopsis_list_of_dates": """
        • Short synopsis of case
        • Chronological list of dates/events
        • Concise and court-usable format
        """,

        "compilations_case_compendium": """
        • Organised index/compilation style
        • Clear categorisation of authorities/documents
        """,

        "amicus_curiae_brief": """
        • Neutral assistance to court
        • Issue-focused and balanced analysis
        """,

        "intervenor_submissions": """
        • Limited intervention scope
        • Explain stake/interest and legal submissions
        """,

        "arbitration_statement_of_claim": """
        • Parties and arbitration agreement
        • Facts
        • Claims
        • Relief sought
        """,

        "arbitration_statement_of_defence": """
        • Jurisdiction objections (if any)
        • Para-wise defence to claims
        • Relief/counter-position
        """,

        "pre_hearing_memorandum": """
        • Identify issues, admissions, documents, witnesses, and relief
        """,

        "post_hearing_brief": """
        • Summarise evidence and submissions after hearing
        • Reinforce key legal points
        """,

        "arb_s16_jurisdictional_plea": """
        • Challenge tribunal jurisdiction
        • Arbitration agreement / arbitrability / scope issues
        """,

        "arb_s19_procedural_submission": """
        • Procedural directions request/response
        • Hearing, evidence, timeline, filing matters
        """,

        "written_submissions_regulator": """
        • Formal regulatory submission
        • Statutory/policy basis
        • Clear requested outcome
        """,

        "pre_hearing_brief_nclt": """
        • Company-law / insolvency hearing prep format
        • Facts, issues, provisions, relief
        """,

        "written_arguments_cci_trai": """
        • Sector-regulator advocacy style
        • Competition/telecom regulatory framing as applicable
        """,
    },

    # POLICY / POLICY DOCUMENT
    "policy_document" : {

        "whistleblower_policy": """
        Draft policy with:
        • Purpose
        • Scope
        • Reporting mechanism
        • Protection against retaliation
        • Investigation framework
        """,

        "csr_policy": """
        • CSR objectives
        • Governance/committee oversight
        • Eligible activities
        • Monitoring/reporting
        """,

        "related_party_transaction_policy": """
        • Identification of RPTs
        • Approval thresholds/process
        • Disclosure/compliance
        """,

        "posh_policy": """
        • Anti-harassment framework
        • Complaint mechanism
        • ICC process
        • Confidentiality and protection
        """,

        "code_of_conduct": """
        • Ethical standards
        • Compliance expectations
        • Misconduct consequences
        """,

        "privacy_policy": """
        • Data collection/use/storage/sharing
        • User rights
        • Security and contact details
        """,

        "cookie_policy": """
        • Types of cookies
        • Purpose
        • Consent/controls
        """,

        "data_retention_policy": """
        • Retention periods
        • Storage/archival/deletion rules
        """,

        "cybersecurity_policy": """
        • Security controls
        • Access management
        • Incident reporting/response
        """,

        "leave_policy": """
        • Leave types
        • Eligibility
        • Approval process
        """,

        "compensation_benefits_policy": """
        • Pay/benefits framework
        • Eligibility and review norms
        """,

        "disciplinary_policy": """
        • Misconduct categories
        • Investigation/disciplinary process
        • Penalties
        """,

        "grievance_redressal_policy": """
        • Complaint submission
        • Escalation matrix
        • Timelines/resolution
        """,
    },

    # CERTIFICATES
    "certificates" : {

        "certificate_of_incorporation": """
        • Formal certificate style
        • Entity name, incorporation details, date, authority
        """,

        "share_certificate": """
        • Shareholder details
        • Number/class of shares
        • Certificate numbering and authority
        """,

        "compliance_certificate_cs": """
        • Secretarial/corporate compliance certification
        • Scope and basis of certification
        """,

        "auditor_certificate": """
        • Auditor-style formal certification
        • Scope, basis, and statement certified
        """,

        "tax_residency_certificate": """
        • Residency status
        • Relevant tax period/jurisdiction
        """,

        "form_15cb": """
        • Chartered accountant certification context
        • Remittance/tax compliance framing
        """,

        "gst_registration_certificate": """
        • Registrant identity and GST registration particulars
        """,

        "noc": """
        • No-objection clearly stated
        • Issuing authority and purpose
        """,

        "certified_copy_order": """
        • Certified-copy style statement
        • Order/judgment reference and authenticity
        """,

        "succession_certificate_court": """
        • Court-issued succession context
        • Estate/debts/securities reference
        """,

        "probate": """
        • Probate certification context
        • Will, testator, executor reference
        """,

        "letters_of_administration_cert": """
        • Estate administration authority context
        • Deceased/applicant reference
        """,

        "encumbrance_certificate": """
        • Property and encumbrance search result framing
        """,

        "khata_mutation_certificate": """
        • Property mutation/municipal record certificate framing
        """,

        "completion_certificate": """
        • Construction/project completion certification framing
        """,
    },

    # OTHER
    "other" : {

        "interrogatories": """
        • Numbered interrogatories
        • Relevant and specific questions only
        """,

        "discovery_disclosure": """
        • Discovery/disclosure format
        • List/document categories and disclosure statements
        """,

        "deposition_transcript": """
        • Question-answer / transcript style
        • Maintain evidentiary neutrality
        """,

        "expert_witness_report": """
        • Qualifications
        • Instructions/documents reviewed
        • Opinion and reasoning
        """,

        "document_brief_exhibit_list": """
        • Organised exhibit/index format
        • Numbered and clearly described
        """,

        "consent_order": """
        • Agreed order format
        • Terms clear, enforceable, and court-appropriate
        """,

        "consent_terms": """
        • Settlement/consent clauses
        • Mutual obligations clearly stated
        """,

        "vakalatnama_misc": """
        • Authority in favour of advocate
        • Party and case details
        """,

        "memo_of_parties": """
        • Correct party array and descriptions
        • Proper cause-title formatting
        """,

        "index_of_documents": """
        • Serial-wise document list
        • Description, date, page reference if available
        """
    },
}