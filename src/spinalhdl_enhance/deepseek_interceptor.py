"""HTTP interceptor that sanitizes DeepSeek reasoning_content from API messages.

DeepSeek's API requires that `reasoning_content` returned in a prior response
must be passed back verbatim in subsequent requests. CrewAI's conversation
memory doesn't preserve this field, which causes 400 errors on multi-turn
calls. This interceptor strips `reasoning_content` from all outgoing messages
so DeepSeek never enters the "thinking mode" round-trip requirement.
"""

from __future__ import annotations

import json
import logging
from typing import Any

import httpx

from crewai.llms.hooks.base import BaseInterceptor

logger = logging.getLogger("DeepSeekInterceptor")
logger.setLevel(logging.DEBUG)
if not logger.handlers:
    ch = logging.StreamHandler()
    ch.setLevel(logging.DEBUG)
    formatter = logging.Formatter('%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    ch.setFormatter(formatter)
    logger.addHandler(ch)

class DeepSeekReasoningInterceptor(BaseInterceptor[httpx.Request, httpx.Response]):
    """Strip reasoning_content from messages before they reach DeepSeek's API."""

    def on_outbound(self, request: httpx.Request) -> httpx.Request:
        content = request.content
        if not content:
            return request

        try:
            body = json.loads(content)
        except (json.JSONDecodeError, TypeError):
            return request

        messages = body.get("messages")
        if not isinstance(messages, list):
            return request

        modified = False
        import re
        thought_pattern = re.compile(r"<thought>\n?(.*?)\n?</thought>\n?(.*)", re.DOTALL)

        for i, msg in enumerate(messages):
            if not isinstance(msg, dict):
                continue

            # Remove any existing reasoning_content to avoid DeepSeek's
            # "reasoning_content must be passed back" error
            if "reasoning_content" in msg:
                logger.debug(f"Removing existing reasoning_content from message {i}.")
                del msg["reasoning_content"]
                modified = True

            # If content has <thought> tags (from our on_inbound merge), strip them
            current_content = msg.get("content")
            if isinstance(current_content, str) and "<thought>" in current_content:
                logger.debug(f"Found <thought> tag in message {i} content. Stripping it.")
                match = thought_pattern.search(current_content)
                if match:
                    # Extract only the actual content, discard the thought
                    actual_content = match.group(2).strip()
                    msg["content"] = actual_content if actual_content else current_content
                    modified = True
                    logger.debug(f"Stripped <thought> from message {i}.")

        if not modified:
            return request

        logger.debug("Modified outbound request to strip reasoning_content.")
        new_content = json.dumps(body, ensure_ascii=False).encode("utf-8")
        return httpx.Request(
            method=request.method,
            url=request.url,
            headers=request.headers,
            content=new_content,
            extensions=request.extensions,
        )

    def on_inbound(self, response: httpx.Response) -> httpx.Response:
        """Capture reasoning_content and merge it into content for persistent memory.

        Special handling: If reasoning_content contains code markers ([BEGIN]/[DONE] or ```),
        treat it as the actual output and move it to content instead of wrapping in <thought>.
        """
        try:
            body = response.json()
        except Exception:
            return response

        modified = False
        choices = body.get("choices", [])
        if not isinstance(choices, list):
            return response

        for choice in choices:
            if not isinstance(choice, dict):
                continue
            message = choice.get("message", {})
            if not isinstance(message, dict):
                continue

            if "reasoning_content" in message:
                rc = message.pop("reasoning_content")
                modified = True
                if isinstance(rc, str) and rc.strip():
                    current_content = message.get("content") or ""

                    # Check if reasoning_content contains code markers
                    has_code_markers = (
                        "[BEGIN]" in rc or "[DONE]" in rc or
                        "```" in rc or
                        "module " in rc or  # Verilog/SystemVerilog
                        "component " in rc  # SpinalHDL/VHDL
                    )

                    if has_code_markers:
                        # Code is in reasoning_content
                        if not current_content.strip():
                            # Content is empty, use reasoning_content as content
                            message["content"] = rc
                            logger.debug("Code found in reasoning_content with empty content. Using reasoning_content as content.")
                        elif len(rc) > len(current_content) * 2:
                            # Reasoning has significantly more content, likely the actual code
                            message["content"] = f"{rc}\n\n{current_content}"
                            logger.debug("Code found in reasoning_content. Merged with content.")
                        else:
                            # Both have content, keep current behavior
                            message["content"] = f"<thought>\n{rc}\n</thought>\n{current_content}"
                            logger.debug("Code in both reasoning and content. Wrapped reasoning in <thought>.")
                    else:
                        # Normal case: reasoning is thinking, content is output
                        # Wrap reasoning in <thought> tags
                        message["content"] = f"<thought>\n{rc}\n</thought>\n{current_content}"
                        logger.debug("Successfully merged reasoning_content into content for persistent memory.")
                else:
                    logger.debug("reasoning_content is empty or not a string. Popped without merging.")

        if not modified:
            return response

        logger.debug("Modifying inbound response payload to wrap reasoning_content.")
        new_content = json.dumps(body, ensure_ascii=False).encode("utf-8")
        # Update headers if necessary (e.g. content-length)
        headers = dict(response.headers)
        headers["Content-Length"] = str(len(new_content))

        return httpx.Response(
            status_code=response.status_code,
            headers=headers,
            content=new_content,
            request=response.request,
            extensions=response.extensions,
        )

    async def aon_outbound(self, request: httpx.Request) -> httpx.Request:
        return self.on_outbound(request)

    async def aon_inbound(self, response: httpx.Response) -> httpx.Response:
        return self.on_inbound(response)
