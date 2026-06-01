from __future__ import annotations

import os
import certifi

os.environ.setdefault("SSL_CERT_FILE", certifi.where())
os.environ.setdefault("REQUESTS_CA_BUNDLE", certifi.where())

from pydantic import BaseModel, Field
from sendgrid import SendGridAPIClient
from sendgrid.helpers.mail import Mail
from agents import Agent, Runner

from .config import settings
from .prompts import EMAIL_SUBJECT_INSTRUCTIONS, HTML_CONVERTER_INSTRUCTIONS

class EmailSubjectOutput(BaseModel):
    subject: str = Field(description="Short professional email subject")

class HtmlEmailOutput(BaseModel):
    html: str = Field(description="Email-safe HTML body")

subject_agent = Agent(
    name="Email Subject Agent",
    instructions=EMAIL_SUBJECT_INSTRUCTIONS,
    model=settings.planner_model,
    output_type=EmailSubjectOutput,
)

html_converter_agent = Agent(
    name="HTML Convert Agent",
    instructions=HTML_CONVERTER_INSTRUCTIONS,
    model=settings.planner_model,
    output_type=HtmlEmailOutput,
)

async def create_email_subject(report_md: str) -> str:
    result = await Runner.run(subject_agent, f"Create an email subject for this report:\n\n{report_md[:4000]}")
    return result.final_output.subject

async def convert_report_to_html(report_md: str) -> str:
    result = await Runner.run(html_converter_agent, f"Convert this markdown report to email HTML:\n\n{report_md}")
    return result.final_output.html

async def send_report_email(to_email: str, report_md: str) -> str:
    if not settings.sendgrid_api_key:
        return "SendGrid is not configured. Missing SENDGRID_API_KEY."

    if not settings.sender_email:
        return "Sender email is not configured. Missing SENDER_EMAIL."

    subject = await create_email_subject(report_md)
    html = await convert_report_to_html(report_md)

    message = Mail(
        from_email=settings.sender_email,
        to_emails=to_email,
        subject=subject,
        html_content=html,
    )

    try:
        sg = SendGridAPIClient(settings.sendgrid_api_key)
        response = sg.send(message)
        return f"Email sent. SendGrid status code: {response.status_code}"
    except Exception as exc:
        return f"Email failed: {exc}"