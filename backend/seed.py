"""Demo data. From the repo root:  python -m backend.seed          (add fake applicants)
                                   python -m backend.seed --reset  (delete the database first)"""
import base64
import sys

from backend.models.application import Application
from backend.repositories.DAL import database_path, initialize
from backend.services.applications import create_application

CVS = {
    "sofia": ["Sofia Rossi - Senior Product Designer", "Milan, Italy", "",
              "8 years in product design, the last 4 on B2B workflow tools.",
              "- Owned research, prototyping and design systems for a 40-person product org.",
              "- Shipped an accessible component library in Figma and code.",
              "Skills: Figma, user research, prototyping, design systems, accessibility."],
    "jamal": ["Jamal Haddad - Frontend Engineer", "Paris, France", "",
              "5 years building React and TypeScript apps for fintech dashboards.",
              "- Built a responsive, accessible data-table component used on 12 pages.",
              "- Wrote unit and end-to-end tests; integrated REST APIs.",
              "Skills: React, TypeScript, accessibility, responsive CSS, testing, REST APIs."],
    "priya": ["Priya Nair - Backend Developer", "Bangalore, India", "",
              "4 years of Java and Spring services for payments.",
              "- Designed REST APIs and database schemas; some HTML and CSS for admin pages.",
              "Skills: Java, Spring, SQL, Docker."],
    "lena": ["Lena Weber - Recruiter", "Berlin, Germany", "",
             "5 years of in-house recruitment for tech teams.",
             "- Sourcing and interviewing for engineering and design roles.",
             "- Weekly stakeholder management with hiring managers; strong candidate experience scores.",
             "Skills: recruitment, sourcing, interviewing, stakeholder management."],
}

PEOPLE = [
    ("Sofia", "Rossi", "sofia.rossi@example.com", "product-designer", "sofia", "I would love to help simplify hiring workflows."),
    ("Jamal", "Haddad", "jamal.haddad@example.com", "frontend-engineer", "jamal", "Accessibility is what I care about most."),
    ("Priya", "Nair", "priya.nair@example.com", "frontend-engineer", "priya", "I want to move towards frontend work."),
    ("Lena", "Weber", "lena.weber@example.com", "talent-partner", "lena", "Candidate experience is my focus."),
]


def make_pdf(lines):
    """A one-page text PDF, enough for the demo (ASCII only)."""
    def esc(text):
        return text.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")
    stream = "BT /F1 11 Tf 15 TL 50 795 Td\n" + "\n".join("(" + esc(line) + ") '" for line in lines) + "\nET"
    objects = [
        "<< /Type /Catalog /Pages 2 0 R >>",
        "<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        "<< /Type /Page /Parent 2 0 R /MediaBox [0 0 595 842] /Contents 4 0 R /Resources << /Font << /F1 5 0 R >> >> >>",
        "<< /Length " + str(len(stream)) + " >>\nstream\n" + stream + "\nendstream",
        "<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
    ]
    out = b"%PDF-1.4\n"
    offsets = []
    for number, body in enumerate(objects, 1):
        offsets.append(len(out))
        out += (str(number) + " 0 obj\n" + body + "\nendobj\n").encode("ascii")
    xref = len(out)
    out += ("xref\n0 " + str(len(objects) + 1) + "\n0000000000 65535 f \n").encode("ascii")
    for offset in offsets:
        out += ("%010d 00000 n \n" % offset).encode("ascii")
    out += ("trailer\n<< /Size " + str(len(objects) + 1) + " /Root 1 0 R >>\nstartxref\n" + str(xref) + "\n%%EOF\n").encode("ascii")
    return out


def main():
    if "--reset" in sys.argv and database_path().exists():
        database_path().unlink()
        print("Deleted", database_path())
    initialize()
    for first, last, email, role, cv, message in PEOPLE:
        pdf = base64.b64encode(make_pdf(CVS[cv])).decode()
        result = create_application(Application(first_name=first, last_name=last, email=email, role_id=role, message=message,
                                                consent=True, resume_name=first + "-" + last + "-CV.pdf", resume_base64=pdf))
        print(first, last, result["status"])


if __name__ == "__main__":
    main()
