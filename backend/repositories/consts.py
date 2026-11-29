MAX_CV = 5 * 1024 * 1024
MAX_BODY = 8 * 1024 * 1024

# How many times the worker retries a draft before marking the application failed.
MAX_AI_ATTEMPTS = 10

# Stable ids are shared with the WordPress form (wordpress/northstar-applications/form-template.txt).
JOBS = [
    {
        "id": "product-designer",
        "title": "Product Designer",
        "description": "Help turn complex hiring workflows into thoughtful, simple experiences across research, interaction design and product details.",
        "requirements": "Figma, user research, prototyping, design systems, accessibility, B2B product experience",
        "tags": "design,remote,europe",
    },
    {
        "id": "frontend-engineer",
        "title": "Frontend Engineer",
        "description": "Build accessible, responsive interfaces for a better hiring experience with React and TypeScript, working closely with design.",
        "requirements": "React, TypeScript, accessibility, responsive CSS, testing, REST APIs",
        "tags": "engineering,remote,europe",
    },
    {
        "id": "talent-partner",
        "title": "Talent Partner",
        "description": "Partner with teams to understand their needs and create a considerate experience for every candidate.",
        "requirements": "recruitment, sourcing, interviewing, stakeholder management, candidate experience",
        "tags": "people,paris,hybrid",
    },
]

COMPANY_NAME = "OnePeak"
COMPANY_DESCRIPTION = "OnePeak is a small digital agency that designs and builds websites, web apps and AI-powered tools for its clients."

# Labels of the three notes edited in Company settings. The AI reads every note in company_knowledge.
ABOUT_LABEL = "About the company"
VALUES_LABEL = "Company values"
PROCESS_LABEL = "Hiring process"
LEGACY_ABOUT_LABEL = "About Northstar"

# Short markdown notes the AI is allowed to use. Edit freely.
KNOWLEDGE = [
    (ABOUT_LABEL, "OnePeak is a small digital agency. We design and build websites, web applications and AI-powered tools for our clients, from first idea to launch and ongoing support. We are a small, remote-friendly team and work directly with the people we build for."),
    (VALUES_LABEL, "- Craft: we care about the details and ship work we are proud of.\n- Clarity: plain language, honest timelines, no jargon.\n- Ownership: everyone takes responsibility for their work from start to finish.\n- Respect for candidates: every applicant gets a considerate, timely answer."),
    (PROCESS_LABEL, "1. Application review (about 5 business days).\n2. Intro call (30 min).\n3. Skills interview.\n4. Team interview.\n5. Offer.\nNever promise a salary, start date or outcome in an email."),
]

DEFAULT_SETTINGS = {"ai_enabled": "true", "automation_paused": "false", "show_demo_data": "true"}
