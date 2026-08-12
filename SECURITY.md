# Security

## Supported version

Security fixes are applied to the current stable release line.

## Network exposure

RPTM Spoolman Helper normally runs inside Home Assistant and supports Ingress. The optional/direct port `8765` is also published because the compact QR deep-link workflow depends on a short LAN URL.

Direct port access bypasses Home Assistant Ingress authentication. Treat it as a trusted-LAN feature only. Do not expose or port-forward it to the Internet.

## Reporting a vulnerability

Please report security issues privately to the repository maintainer rather than opening a public issue containing exploit details or secrets.
