import smtplib
import ssl
from dataclasses import dataclass, field
from email.message import EmailMessage

from systhink.ports import MailError

TIMEOUT_SECONDS = 15


@dataclass(frozen=True)
class GmailMailer:
    """Gửi bằng chính Gmail của bạn. Mật khẩu là mật khẩu ứng dụng, không phải mật khẩu Google."""

    address: str
    app_password: str = field(repr=False)
    host: str = "smtp.gmail.com"
    port: int = 465

    def send(self, email: str, subject: str, text: str, reply_to: str = "") -> None:
        message = EmailMessage()
        message["Subject"] = subject
        message["From"] = f"systhink <{self.address}>"
        message["To"] = email
        if reply_to:
            message["Reply-To"] = reply_to
        message.set_content(text)
        try:
            with smtplib.SMTP_SSL(
                self.host, self.port, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context()
            ) as server:
                # Google hiển thị mật khẩu ứng dụng thành bốn nhóm có dấu cách.
                server.login(self.address, self.app_password.replace(" ", ""))
                server.send_message(message)
        except (OSError, smtplib.SMTPException) as error:
            raise MailError("Không gửi được thư. Hãy thử lại sau ít phút.") from error
