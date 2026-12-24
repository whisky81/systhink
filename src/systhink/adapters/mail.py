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

    def send_code(self, email: str, code: str) -> None:
        message = EmailMessage()
        # Không để mã trong tiêu đề: tiêu đề hiện trên màn hình khóa của điện thoại.
        message["Subject"] = "Mã đăng nhập systhink"
        message["From"] = f"systhink <{self.address}>"
        message["To"] = email
        message.set_content(
            f"Mã đăng nhập của bạn là: {code}\n\n"
            "Mã dùng được một lần, trong 10 phút, trên đúng trình duyệt đã xin mã.\n"
            "Nếu bạn không xin mã này thì bỏ qua thư. Đừng gửi mã cho ai.\n"
        )
        try:
            with smtplib.SMTP_SSL(
                self.host, self.port, timeout=TIMEOUT_SECONDS, context=ssl.create_default_context()
            ) as server:
                # Google hiển thị mật khẩu ứng dụng thành bốn nhóm có dấu cách.
                server.login(self.address, self.app_password.replace(" ", ""))
                server.send_message(message)
        except (OSError, smtplib.SMTPException) as error:
            raise MailError("Không gửi được thư. Hãy thử lại sau ít phút.") from error
