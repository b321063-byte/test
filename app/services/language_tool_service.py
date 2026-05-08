import httpx
from typing import Dict, Any, Optional, List
from fastapi import HTTPException
import os

class LanguageToolService:
    def __init__(self):
        self.api_url = os.getenv(
            "LANGUAGETOOL_API_URL", 
            "https://api.languagetool.org/v2/check" 
        )
        self.default_language = "en-GB"  
        self.timeout = 30.0
    
     # Check text for grammar, spelling, and style issues using LanguageTool API.
    async def check_text(
        self, 
        text: str, 
        language: str = "en-GB",
        enabled_rules: Optional[List[str]] = None,
        disabled_rules: Optional[List[str]] = None,
        enabled_categories: Optional[List[str]] = None,
        disabled_categories: Optional[List[str]] = None,
        enable_hidden_rules: bool = False
    ) -> Dict[str, Any]:
       
        if not text or not text.strip():
            return {
                "software": {
                    "name": "LanguageTool",
                    "version": "6.0",
                    "apiVersion": 1,
                    "premium": False
                },
                "language": {
                    "name": language,
                    "code": language
                },
                "matches": []
            }
        
       
        data = {
            "text": text,
            "language": language,
        }
        
        # Add optional parameters
        if enabled_rules:
            data["enabledRules"] = ",".join(enabled_rules)
        
        if disabled_rules:
            data["disabledRules"] = ",".join(disabled_rules)
        
        if enabled_categories:
            data["enabledCategories"] = ",".join(enabled_categories)
        
        if disabled_categories:
            data["disabledCategories"] = ",".join(disabled_categories)
        
        if enable_hidden_rules:
            data["enableHiddenRules"] = "true"
        
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.post(
                    self.api_url,
                    data=data,
                    headers={
                        "Content-Type": "application/x-www-form-urlencoded",
                        "Accept": "application/json"
                    }
                )
                
                response.raise_for_status()
                result = response.json()
                
                enhanced_result = self._enhance_response(result)
                
                if "software" not in enhanced_result:
                    enhanced_result["software"] = {
                        "name": "LanguageTool",
                        "version": "unknown",
                        "apiVersion": 1,
                        "premium": False
                    }
                
                # Ensure software fields have correct types
                if "apiVersion" not in enhanced_result["software"]:
                    enhanced_result["software"]["apiVersion"] = 1
                if "premium" not in enhanced_result["software"]:
                    enhanced_result["software"]["premium"] = False
                
                # Ensure language is present
                if "language" not in enhanced_result:
                    enhanced_result["language"] = {
                        "name": language,
                        "code": language
                    }
                
                return enhanced_result
        
        except httpx.TimeoutException:
            raise HTTPException(
                status_code=504,
                detail="LanguageTool API request timed out"
            )
        except httpx.HTTPStatusError as e:
            error_detail = f"LanguageTool API error: {e.response.status_code}"
            try:
                error_body = e.response.json()
                error_detail += f" - {error_body.get('message', str(e))}"
            except:
                error_detail += f" - {str(e)}"
            
            raise HTTPException(
                status_code=e.response.status_code,
                detail=error_detail
            )
        except Exception as e:
            raise HTTPException(
                status_code=500,
                detail=f"Error checking text: {str(e)}"
            )
    
    # Add additional categorization and metadata to matches
    def _enhance_response(self, result: Dict[str, Any]) -> Dict[str, Any]:
        if "matches" in result:
            for match in result["matches"]:
                # Add issue type categorization
                if "rule" in match:
                    rule = match["rule"]
                    if "issueType" not in rule:
                        # Infer issue type from category
                        category_id = rule.get("category", {}).get("id", "")
                        rule["issueType"] = self._infer_issue_type(category_id, rule.get("id", ""))
        
        return result
    
    # Infer issue type from category and rule ID
    def _infer_issue_type(self, category_id: str, rule_id: str) -> str:
        category_id_lower = category_id.lower()
        rule_id_lower = rule_id.lower()
        
        if "spell" in category_id_lower or "spell" in rule_id_lower:
            return "misspelling"
        elif "grammar" in category_id_lower:
            return "grammar"
        elif "typo" in category_id_lower or "typography" in rule_id_lower:
            return "typographical"
        elif "style" in category_id_lower:
            return "style"
        elif "whitespace" in category_id_lower or "whitespace" in rule_id_lower:
            return "whitespace"
        elif "punctuation" in category_id_lower:
            return "grammar"
        else:
            return "uncategorized"
    
    async def get_supported_languages(self) -> List[Dict[str, str]]:
        try:
            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.get(
                    "https://api.languagetool.org/v2/languages"
                )
                response.raise_for_status()
                return response.json()
        except Exception as e:
            # Return a default list if API fails
            print(f"Error fetching languages: {e}")
            return [
                {"name": "British English", "code": "en-GB", "longCode": "en-GB"},
                {"name": "American English", "code": "en-US", "longCode": "en-US"},
                {"name": "Australian English", "code": "en-AU", "longCode": "en-AU"},
                {"name": "Canadian English", "code": "en-CA", "longCode": "en-CA"},
            ]

# Singleton instance
language_tool_service = LanguageToolService()