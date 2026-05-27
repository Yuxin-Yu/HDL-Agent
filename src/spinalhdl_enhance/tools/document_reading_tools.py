import re
from typing import Any, Type, Optional
from pydantic import BaseModel, Field
from crewai.tools import BaseTool
import os

class ReadMarkdownOutlineInput(BaseModel):
    file_path: str = Field(..., description="The absolute path of the Markdown file to parse.")

class ReadMarkdownOutlineTool(BaseTool):
    name: str = "Read Markdown Outline"
    description: str = "Extracts and returns the Markdown outline (headings) of a given file. Use this to understand the structure of a large document before reading specific sections."
    args_schema: Type[BaseModel] = ReadMarkdownOutlineInput

    def _run(self, file_path: str) -> str:
        try:
            if not os.path.exists(file_path):
                return f"Error: File '{file_path}' does not exist."
            
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
                
            outline = []
            for i, line in enumerate(lines, 1):
                if re.match(r'^#{1,6}\s+', line):
                    outline.append(f"Line {i}: {line.strip()}")
            
            if not outline:
                return "No Markdown headings found in the file."
                
            return "\n".join(outline)
        except Exception as e:
            return f"Error reading document outline: {e}"

class ReadFileSectionInput(BaseModel):
    file_path: str = Field(..., description="The absolute path of the file to read.")
    start_line: int = Field(..., description="The starting line number (1-indexed).")
    end_line: int = Field(..., description="The ending line number (inclusive).")

class ReadFileSectionTool(BaseTool):
    name: str = "Read File Section"
    description: str = "Reads and returns a specific section of a file from start_line to end_line. Use this after inspecting the outline to read the exact content you need."
    args_schema: Type[BaseModel] = ReadFileSectionInput

    def _run(self, file_path: str, start_line: int, end_line: int) -> str:
        try:
            if not os.path.exists(file_path):
                return f"Error: File '{file_path}' does not exist."
                
            if start_line < 1:
                return "Error: start_line must be >= 1."
            if end_line < start_line:
                return "Error: end_line must be >= start_line."
                
            with open(file_path, "r", encoding="utf-8") as f:
                lines = f.readlines()
                
            if start_line > len(lines):
                return f"Error: start_line ({start_line}) is beyond the end of the file ({len(lines)} lines)."
                
            # Convert to 0-indexed and slice
            section_lines = lines[start_line - 1 : end_line]
            
            # Prepend line numbers for better context
            result = []
            for i, line in enumerate(section_lines, start_line):
                result.append(f"{i}: {line.rstrip('\n')}")
                
            return "\n".join(result)
        except Exception as e:
            return f"Error reading file section: {e}"
