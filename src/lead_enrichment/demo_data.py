"""Built-in realistic B2B HTML fixtures (including JSON-LD, Cloudflare cfemail, booking tools)."""

# Cloudflare cfemail hex helper: key=0x42
# "ops@vanguardfreight.io" -> 422d32310234232c25372330262430272b252a366c2b2d
DEMO_HTML_FIXTURES: dict[str, dict[str, object]] = {
    "https://vanguardfreight.io": {
        "mx_valid": True,
        "mx_provider": "Google Workspace",
        "html": """
        <html>
          <head>
            <title>Vanguard Freight — B2B Logistics & Customs Automation</title>
            <meta property="og:site_name" content="Vanguard Freight" />
            <meta name="description" content="Enterprise freight forwarding and manual customs document processing across US & EU ports." />
            <script type="application/ld+json">
              {"@type": "Organization", "name": "Vanguard Freight", "industry": "Logistics & Freight", "sameAs": ["https://linkedin.com/company/vanguardfreight"]}
            </script>
            <script src="https://js.hs-scripts.com/12345.js"></script>
            <script src="https://www.googletagmanager.com/gtag/js?id=G-123"></script>
          </head>
          <body>
            <h1>Modern Freight Forwarding</h1>
            <p>We process thousands of bills of lading and carrier quotes manually via spreadsheets and email.</p>
            <a href="/pricing">Pricing</a>
            <a href="/careers">We're Hiring Operations Coordinator &amp; Data Entry Specialist</a>
            <a href="/contact">Contact</a>
            <a href="https://calendly.com/vanguard-freight/demo">Book Demo</a>
            <span class="__cf_email__" data-cfemail="422d32310234232c25372330262430272b252a366c2b2d">[email&#160;protected]</span>
          </body>
        </html>
        """,
    },
    "https://apexclinicgroup.com": {
        "mx_valid": True,
        "mx_provider": "Microsoft 365",
        "html": """
        <html>
          <head>
            <title>Apex Dental & MedSpa Group — Multi-Location Clinics</title>
            <meta name="description" content="14 private clinics across Texas offering dental implants and aesthetic procedures." />
          </head>
          <body>
            <h1>Patient Care Across 14 Locations</h1>
            <p>Call our front desk to book an appointment or request insurance verification forms.</p>
            <script src="/wp-content/themes/apex/app.js"></script>
            <a href="/contact">Book Now</a>
            <a href="https://linkedin.com/company/apexclinicgroup">LinkedIn</a>
            <a href="mailto:hello@apexclinicgroup.com">hello@apexclinicgroup.com</a>
          </body>
        </html>
        """,
    },
    "https://northstarrevops.co": {
        "mx_valid": True,
        "mx_provider": "Google Workspace",
        "html": """
        <html>
          <head>
            <title>Northstar RevOps — B2B Outbound & HubSpot Agency</title>
            <meta property="og:site_name" content="Northstar RevOps" />
            <meta name="description" content="We help SaaS teams scale cold email, lead research, and HubSpot RevOps pipelines." />
            <script src="https://widget.intercom.io/widget/abc"></script>
            <script src="https://js.hs-scripts.com/77211.js"></script>
          </head>
          <body>
            <h1>Outbound & CRM Consulting</h1>
            <p>Our analysts manually verify 5,000+ prospect lists weekly from directories and LinkedIn.</p>
            <a href="/pricing">Retainers</a>
            <a href="/careers">Hiring SDR &amp; Lead Researcher</a>
            <a href="https://calendly.com/northstar-revops/intro">Calendly</a>
            <a href="https://x.com/northstarrevops">X</a>
            <a href="https://linkedin.com/company/northstarrevops">LinkedIn</a>
            <a href="mailto:founders@northstarrevops.co">founders@northstarrevops.co</a>
          </body>
        </html>
        """,
    },
    "https://kineticecom.shop": {
        "mx_valid": True,
        "mx_provider": "Google Workspace",
        "html": """
        <html>
          <head>
            <title>Kinetic Outdoor Gear — Direct-to-Consumer E-Commerce</title>
            <meta name="description" content="High-performance camping and alpine equipment shipped worldwide via Shopify Plus." />
            <script src="https://cdn.shopify.com/s/files/1/store.js"></script>
            <script src="https://static.klaviyo.com/onsite/js/klaviyo.js"></script>
          </head>
          <body>
            <h1>Gear Built for Altitude</h1>
            <p>Track competitor pricing across 40+ retail marketplaces and manage supplier catalog updates.</p>
            <a href="/contact">Wholesale Inquiries</a>
            <a href="mailto:wholesale@kineticecom.shop">wholesale@kineticecom.shop</a>
          </body>
        </html>
        """,
    },
    "https://meridianlegal.us": {
        "mx_valid": True,
        "mx_provider": "Microsoft 365",
        "html": """
        <html>
          <head>
            <title>Meridian Corporate Law — M&A & Compliance Counsel</title>
            <meta name="description" content="Boutique corporate law firm handling due diligence, contracts, and intake." />
          </head>
          <body>
            <h1>Contract Review & Due Diligence</h1>
            <p>Schedule an intake call with our paralegal team to review NDAs and vendor agreements.</p>
            <a href="/contact">Contact</a>
            <a href="/careers">Hiring Paralegal &amp; Associate</a>
            <a href="https://linkedin.com/company/meridianlegal">LinkedIn</a>
            <a href="mailto:intake@meridianlegal.us">intake@meridianlegal.us</a>
          </body>
        </html>
        """,
    },
    "https://orbitalquant.xyz": {
        "mx_valid": True,
        "mx_provider": "Proton Mail",
        "html": """
        <html>
          <head>
            <title>Orbital Quant — On-Chain Liquidity & Market Intelligence</title>
            <meta name="description" content="Quantitative crypto research desk tracking DEX liquidity, whale wallets, and protocol risk." />
            <script src="/_next/static/chunks/main.js"></script>
            <script src="https://cdn.posthog.com/array.js"></script>
          </head>
          <body>
            <h1>Real-Time Digital Asset Analytics</h1>
            <p>Aggregating multi-chain events, governance alerts, and social sentiment into unified feeds.</p>
            <a href="/pricing">API Access</a>
            <a href="https://github.com/orbitalquant">GitHub</a>
            <a href="https://x.com/orbitalquant">X</a>
            <a href="mailto:research@orbitalquant.xyz">research@orbitalquant.xyz</a>
          </body>
        </html>
        """,
    },
    "https://beaconstaffing.com": {
        "mx_valid": True,
        "mx_provider": "Google Workspace",
        "html": """
        <html>
          <head>
            <title>Beacon Tech Staffing — Engineering & Finance Recruiting</title>
            <meta name="description" content="Specialized technical recruiting agency placing senior engineers across North America." />
            <script src="https://js.hs-scripts.com/99881.js"></script>
          </head>
          <body>
            <h1>Recruiting at Scale</h1>
            <p>Sourcing passive candidates from GitHub, job boards, and niche communities every day.</p>
            <a href="/careers">Hiring Technical Recruiter</a>
            <a href="/contact">Hire Talent</a>
            <a href="https://cal.com/beacon/intro">Book Call</a>
            <a href="https://linkedin.com/company/beaconstaffing">LinkedIn</a>
            <a href="mailto:talent@beaconstaffing.com">talent@beaconstaffing.com</a>
          </body>
        </html>
        """,
    },
    "https://localbakerydemo.org": {
        "mx_valid": False,
        "mx_provider": "No MX",
        "html": """
        <html>
          <head>
            <title>Sunny Crust Neighborhood Bakery</title>
            <meta name="description" content="Fresh sourdough bread and pastries baked daily." />
          </head>
          <body>
            <h1>Visit Us Today</h1>
            <p>Open 7am to 4pm on Main Street.</p>
          </body>
        </html>
        """,
    },
}
