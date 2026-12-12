# Security policy

The Bridge runs local commands with the current Windows user's permissions. In particular, `rtk_shell` can execute arbitrary PowerShell commands requested by the connected MCP client. Use Claude Desktop permission prompts and do not connect untrusted agents or prompts to this local server.

The MCP server uses stdio and does not open a network port. It does not transmit project files or API keys to a remote service. RTK's own upstream behavior, configuration, and telemetry are governed by RTK's source and license; review upstream documentation before deployment.

Please report vulnerabilities privately to the repository maintainer rather than opening a public issue with exploit details.
