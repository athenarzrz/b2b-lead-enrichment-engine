import dns.asyncresolver
import dns.exception


def classify_mx_host(mx_hosts: list[str]) -> str:
    """Classify email provider from MX exchange hostnames."""
    if not mx_hosts:
        return "No MX"

    joined = " ".join(h.lower() for h in mx_hosts)
    if "google.com" in joined or "googlemail.com" in joined or "smtp.google" in joined:
        return "Google Workspace"
    if "outlook.com" in joined or "protection.outlook" in joined or "mail.eo.outlook" in joined:
        return "Microsoft 365"
    if "zoho." in joined:
        return "Zoho Mail"
    if "protonmail." in joined or "proton.ch" in joined:
        return "Proton Mail"
    if "messagingengine.com" in joined or "fastmail" in joined:
        return "Fastmail"
    if "secureserver.net" in joined:
        return "GoDaddy"
    if "mimecast." in joined:
        return "Mimecast"
    if "pphosted." in joined:
        return "Proofpoint"
    return "Custom MX"


async def verify_domain_mx(domain: str, timeout: float = 3.0) -> tuple[bool | None, str]:
    """Resolve MX records for a domain without raising unhandled DNS exceptions."""
    clean_domain = domain.strip().lower().rstrip(".")
    if not clean_domain:
        return False, "No MX"

    resolver = dns.asyncresolver.Resolver()
    resolver.timeout = timeout
    resolver.lifetime = timeout

    try:
        answers = await resolver.resolve(clean_domain, "MX")
        hosts = [str(rdata.exchange).rstrip(".") for rdata in answers]
        if not hosts:
            return False, "No MX"
        return True, classify_mx_host(hosts)
    except (dns.asyncresolver.NXDOMAIN, dns.asyncresolver.NoAnswer):
        return False, "No MX"
    except dns.exception.DNSException:
        return None, "DNS Timeout"
