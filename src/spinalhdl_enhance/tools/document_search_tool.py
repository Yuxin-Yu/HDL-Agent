import re
from typing import Any, Type
from pydantic import BaseModel, Field
from crewai.tools import BaseTool

class DocumentSearchInput(BaseModel):
    query: str = Field(..., description="Keywords to search for in the full requirement document.")
    max_results: int = Field(default=3, description="Maximum number of sections to return.")

class DocumentSearchTool(BaseTool):
    name: str = "Requirement Document Search"
    description: str = "Searches the full user requirement document for specific keywords. Use this tool to retrieve details from the original ultra-large prompt."
    args_schema: Type[BaseModel] = DocumentSearchInput
    document_path: str = ""

    def __init__(self, **kwargs: Any):
        super().__init__(**kwargs)

    def _run(self, query: str, max_results: int = 3) -> str:
        try:
            with open(self.document_path, "r", encoding="utf-8") as f:
                content = f.read()
        except Exception as e:
            return f"Error reading document: {e}"

        # Split by Markdown headers
        sections = re.split(r'\n(?=#+ )', content)
        if len(sections) == 1:
            # Fallback to paragraph splitting if no headers
            sections = re.split(r'\n\s*\n', content)

        keywords = [k.lower() for k in re.split(r'\W+', query) if k]
        
        scored_sections = []
        for sec in sections:
            score = 0
            sec_lower = sec.lower()
            for kw in keywords:
                if kw in sec_lower:
                    score += sec_lower.count(kw)
            if score > 0:
                scored_sections.append((score, sec.strip()))

        if not scored_sections:
            return "No matching sections found in the document."

        scored_sections.sort(key=lambda x: x[0], reverse=True)
        top_sections = [sec for score, sec in scored_sections[:max_results]]
        
        return "\n\n---\n\n".join(top_sections)
