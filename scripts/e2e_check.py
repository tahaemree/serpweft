"""Exercise the installed package via stdio, with no Google identity."""

import asyncio
import json
import sys
import tempfile
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def check():
    with tempfile.TemporaryDirectory() as folder:
        params = StdioServerParameters(
            command=sys.executable,
            args=["-I", "-m", "gsc_server"],
            cwd=folder,
            env={
                "GSC_ALLOWED_SITES": "",
                "GSC_PROFILE": "",
                "GSC_CREDENTIALS_PATH": "",
            },
        )
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            prompt = await client.get_prompt("seo_fix")
            assert "plan_page_fix" in prompt.messages[0].content.text
            tools = (await client.list_tools()).tools
            assert all(t.annotations.read_only_hint and t.output_schema for t in tools)
            assert sum(bool(t.output_schema.get("properties")) for t in tools) >= 5
            caps = await client.call_tool("get_capabilities", {})
            assert caps.structured_content["allowed_property_count"] == 0
            assert json.loads(caps.content[0].text)["allowed_property_count"] == 0
            for name, args in [
                ("list_properties", {}),
                ("diagnose_crawl", {"site_url":"sc-domain:invalid.example"}),
                ("review_project_change", {"site_url":"sc-domain:invalid.example","page_url":"https://invalid.example/"}),
                ("seo_health_report", {"site_url": "sc-domain:invalid.example"}),
                ("prioritize_pages", {"site_url": "sc-domain:invalid.example"}),
            ]:
                result = await client.call_tool(name, args)
                assert result.is_error and "GSC_ALLOWED_SITES" in result.content[0].text
            assert {"audit_page_html", "plan_page_fix", "measure_page_change"} <= {
                t.name for t in tools
            }
            print(f"{len(tools)} read-only tools. Unconfigured access denied.")
        params.env["GSC_ALLOWED_SITES"] = "sc-domain:example.org"
        async with stdio_client(params) as streams, ClientSession(*streams) as client:
            await client.initialize()
            audit = await client.call_tool(
                "audit_page_html",
                {
                    "site_url": "sc-domain:example.org",
                    "page_url": "https://example.org/",
                    "html": "<title>Public</title><meta name=robots content=noindex>",
                },
            )
            assert not audit.is_error
            assert "noindex" in {f["code"] for f in audit.structured_content["findings"]}
            preview = await client.call_tool(
                "preview_seo_change",
                {
                    "site_url": "sc-domain:example.org",
                    "page_url": "https://example.org/",
                    "kind": "template",
                    "source_files": ["../private"],
                },
            )
            assert preview.is_error and "relative" in preview.content[0].text
            print("Offline structured HTML and preview checks passed.")


if __name__ == "__main__":
    asyncio.run(check())
