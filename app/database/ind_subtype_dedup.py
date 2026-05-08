INDIA_SUBTYPE_DEDUP = {
 
    # PETITIONS
    "petition": {

        "writ_petition_hc": """
        • Ensure only ONE Cause Title exists
        • Ensure jurisdiction is clearly mentioned
        • Ensure Grounds are labeled (A, B, C…)
        • Avoid duplication between Facts and Grounds
        """,
        
        "pil": """
        • Ensure clear public interest statement
        • Ensure locus standi is justified
        • Avoid personal/private dispute framing
        """,
        
        "slp": """
        • Ensure impugned judgment/order is mentioned once
        • Ensure "Questions of Law" section exists
        • Maintain appellate nature of arguments
        """
    },
    
    # WRITTEN SUBMISSIONS
    "written_submission" : {

        "written_arguments": """
        • Ensure issue-wise structured arguments
        • Do NOT mix facts and legal arguments
        • Remove repetition across submissions
        """
    },

    # AFFIDAVITS
    "affidavit": {

        "company_director_affidavit": """
        • Maintain formal corporate declaration tone
        • Preserve "That..." format
        • Ensure designation and authority clarity
        """,
        
        "evidence_affidavit": """
        • Preserve strict "That..." format
        • Ensure evidentiary statements are clear
        • Avoid arguments or legal conclusions
        """,
    },
    
    # DEEDS
    "deed" : {

        "will_deed": """
        • Preserve testamentary intent clearly
        • Do NOT merge bequests
        • Maintain clarity of beneficiaries
        """,
        
        "assignment_deed": """
        • Preserve assignor/assignee roles clearly
        • Maintain transfer clauses strictly
        • Do NOT merge rights and obligations
        """
    },

    # REVISION / REVIEW
    "revision_review" : {

        "review_tribunal_orders": """
        • Ensure error apparent on record is clearly stated
        • Avoid repetition of original arguments
        • Maintain review scope (not appeal)
        """,
    },
    
    # AGREEMENTS / CONTRACTS
    "agreement_contract" : {

        "service_agreement": """
        • NEVER merge clauses unless identical
        • Preserve clause numbering (1.1, 1.2…)
        • Maintain definitions exactly
        """,
        
        "licensing_agreement": """
        • Preserve licensing scope and rights clearly
        • Do NOT merge obligations
        """,
        
        "lease_rent_agreement": """
        • Preserve rent, term, and deposit clauses clearly
        • Do NOT merge obligations
        """,
    },
    
    # COMPLAINTS / PLAINTS
    "plaint_complaint_claim" : {

        "consumer_complaint": """
        • Ensure clear cause of action
        • Avoid repetition of facts
        • Ensure relief aligns with complaint
        """,
    },
    
    # LEGAL OPINION
    "legal_opinion_advisory": {

        "title_search_opinion": """
        • Maintain analytical tone
        • Do NOT convert into pleading format
        • Ensure structured reasoning
        """,
    },
    
    # NOTICES
    "notice" : {

        "show_cause_notice": """
        • Ensure clear allegation and demand
        • Avoid repetition
        • Maintain formal tone
        """,
        
        "legal_notice": """
        • Ensure clear demand and timeline
        • Avoid duplication of facts
        • Maintain assertive tone
        """,
    },
    
    # DEFENCE
    "written_statement_defence" : {

        "written_statement_cpc": """
        • Ensure strict para-wise reply (Order VIII CPC)
        • Each paragraph must correspond to plaint
        • Do NOT merge responses across paragraphs
        """,
    },
    
    # REPRESENTATION
    "memorandum_representation" : {

        "representation_to_authority": """
        • Ensure formal request structure
        • Avoid repetition
        • Maintain clarity in request
        """,
    },

    # APPLICATIONS
    "application" : {

        "ad_interim_relief": """
        • Emphasize urgency and irreparable harm
        • Keep concise and focused
        • Avoid repetition
        """,
        
        "impleadment_of_parties": """
        • Clearly justify addition of party
        • Avoid duplication of facts
        """,
        
        "interim_bail_application": """
        • Highlight urgency and grounds clearly
        • Maintain criminal law tone
        • Avoid repetition
        """,
        
        "caveat_application": """
        • Ensure caveat right is clearly stated
        • Maintain preventive nature
        • Avoid unnecessary facts
        """,
        
        "exemption_application": """
        • Clearly state exemption sought
        • Keep concise and specific
        """,
        
        "stay_application": """
        • Ensure urgency and irreparable harm clearly stated
        • Avoid repetition
        """,
        
        "objection_to_execution": """
        • Clearly state grounds of objection
        • Avoid repetition of original case facts
        • Focus only on execution-stage issues
        """,
    },
    
    # APPEALS
    "appeal" : {

        "appeal_against_conviction": """
        • Clearly challenge conviction basis
        • Maintain criminal law context
        • Do NOT merge distinct grounds
        """,

        "appeal_statutory": """
        • Ensure statutory provision is referenced
        • Maintain legal grounds separately
        """,

        "cestat_appeal": """
        • Maintain statutory reference clarity
        • Do NOT merge legal grounds
        """,
    },
    
    # REPLY / REJOINDER
    "reply_rejoinder_response" : {
        
        "reply_arbitration_notice": """
        • Ensure point-wise reply
        • Avoid repetition of original claims
        """,
        
        "rejoinder_replication": """
        • Respond strictly to written statement/reply
        • Avoid repetition of original petition
        • Maintain rebuttal structure
        """
    },

}