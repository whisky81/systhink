"""17 bài học, tóm tắt lại bằng lời của app.

Ý tưởng lấy từ bài viết "How to Use Systems Thinking to Win at Life". Repo công khai nên ở đây
không có bản dịch hay hình của bài gốc.
"""

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class Lesson:
    idea: str
    try_it: str
    in_app: str


LESSON_TEXT = {
    1: Lesson(
        "Cái bạn thấy là sự kiện. Nhiều sự kiện giống nhau là khuôn mẫu. Thứ sinh ra khuôn mẫu là "
        "cấu trúc, và sửa ở đó thì sự kiện mới thôi quay lại.",
        "Lần thứ hai gặp cùng một chuyện, so điều xảy ra ngay trước nó ở cả hai lần.",
        "Vấn đề có từ hai lần xảy ra thì phải điền phần “ngay trước đó” mới đóng được.",
    ),
    2: Lesson(
        "Hệ thống gồm các phần tác động lẫn nhau để phục vụ một mục đích. Thay một phần mà giữ "
        "nguyên mọi kết nối thì kết quả cũ thường trở lại.",
        "Trước khi đổi một thứ, liệt kê những thứ quanh nó sẽ không đổi.",
        "Mỗi vấn đề có một bản đồ và một ô mục đích.",
    ),
    3: Lesson(
        "Trữ lượng là thứ tích lũy dần, như nước trong bể. Bạn không chỉnh thẳng mực nước được, "
        "chỉ chỉnh được vòi vào và lỗ thoát.",
        "Chọn một thứ bạn muốn có nhiều hơn, rồi viết ra cái gì làm nó đầy và cái gì làm nó cạn.",
        "Trên bản đồ, đánh dấu mục là trữ lượng thì nó nằm giữa.",
    ),
    4: Lesson(
        "Có thứ càng nhiều thì càng tăng nhanh, như lãi sinh lãi. Nó chạy theo cả hướng có lợi lẫn "
        "hướng có hại, và lúc đầu luôn trông vô hại.",
        "Tìm thứ đang tự nuôi mình theo hướng xấu và chặn khi nó còn nhỏ.",
        "Bản đồ tô riêng các vòng củng cố.",
    ),
    5: Lesson(
        "Có thứ luôn bị kéo về một mức quen thuộc, như máy điều nhiệt giữ nhiệt độ phòng. Dùng sức "
        "đẩy nó đi thì được một lúc rồi nó lại về chỗ cũ.",
        "Nếu bạn cứ quay về điểm xuất phát, hãy tìm lực kéo và đổi chính cái mức đó.",
        "Bản đồ tô riêng các vòng cân bằng.",
    ),
    6: Lesson(
        "Làm xong chưa thấy gì không có nghĩa là không có tác dụng. Sốt ruột lúc này dễ dẫn tới "
        "làm quá tay hoặc bỏ cuộc ngay trước khi có kết quả.",
        "Hẹn trước ngày chấm. Trước ngày đó chỉ chấm việc mình có làm hay không.",
        "App khóa phần chấm kết quả cho tới ngày bạn đã hẹn.",
    ),
    7: Lesson(
        "Tăng trưởng nào cũng dựa vào một thứ có hạn. Khi thứ đó cạn, làm nhiều hơn theo cách cũ "
        "không đi thêm được nữa.",
        "Khi tiến độ đứng yên, hỏi mình vừa dùng hết cái gì.",
        "Thêm giới hạn thành một mục trên bản đồ và nối nó với thứ nó kìm lại.",
    ),
    8: Lesson(
        "Quy trình nhiều bước chạy nhanh bằng bước chậm nhất. Cải thiện bước khác cho cảm giác "
        "hiệu quả nhưng không đổi kết quả.",
        "Viết ra mọi bước, tìm bước chậm nhất, chỉ sửa bước đó, rồi tìm lại từ đầu.",
        "Điền các bước vào ô bên dưới, app chỉ ra nút thắt.",
    ),
    9: Lesson(
        "Có vài chỗ mà đổi một chút thì cả hệ thống đổi theo. Chúng thường ở xa chỗ vấn đề lộ ra.",
        "Trước khi cố gắng mỗi ngày, tìm việc chỉ cần làm một lần.",
        "Khi tạo thay đổi, có ô “làm một lần rồi nó tự chạy tiếp”.",
    ),
    10: Lesson(
        "Mục tiêu nói bạn muốn gì. Hệ thống là việc bạn làm vào một ngày bình thường, và chỉ nó "
        "tạo ra kết quả.",
        "Đổi mỗi mục tiêu thành một việc và một thời điểm trong ngày.",
        "Khi tạo thay đổi, app hỏi bạn làm lúc nào.",
    ),
    11: Lesson(
        "Người ta làm việc dễ bắt đầu và bỏ việc nhiều bước. Sắp xếp lại xung quanh thường "
        "mạnh hơn quyết tâm.",
        "Bớt một bước cho việc muốn làm, thêm một bước cho việc muốn tránh.",
        "Khi tạo thay đổi, app hỏi bớt được bước nào.",
    ),
    12: Lesson(
        "Cách chữa cháy làm vấn đề im đi hôm nay và lớn lên ngày mai. Dấu hiệu là bạn cần nó ngày "
        "càng dày hoặc ngày càng nhiều.",
        "Ghi lại mỗi lần dùng cách chữa cháy để thấy xu hướng.",
        "Phần sửa nhanh của mỗi vấn đề tự báo động khi có dấu hiệu đó.",
    ),
    13: Lesson(
        "Hệ thống chạy kín công suất thì một chuyện nhỏ cũng làm đổ dây chuyền. Phần dư trông lãng "
        "phí cho tới ngày có chuyện.",
        "Cố ý chừa một phần tiền và một phần thời gian không lên kế hoạch.",
        "Khi tạo thay đổi, app hỏi hôm có chuyện bất ngờ thì sao.",
    ),
    14: Lesson(
        "Tom được tăng lương nhưng một năm sau vẫn không dư đồng nào, vì chi tiêu tự lớn cho bằng "
        "thu nhập. Kiếm thêm không đụng tới vòng lặp đó.",
        "Chuyển phần muốn giữ đi trước khi nó kịp thành tiền tiêu được.",
        "Trang mô phỏng có sẵn con số của Tom. Bản đồ mẫu Tom nằm trong mỗi bản đồ trống.",
    ),
    15: Lesson(
        "Anna làm thêm giờ mà dự án vẫn dở dang, vì tất cả đều kẹt ở khâu chờ khách duyệt. Nhận "
        "thêm việc trong lúc chờ chỉ làm hàng đợi dài ra.",
        "Đặt giới hạn cho số việc đang chờ, và lo khâu chờ từ ngày đầu.",
        "App chỉ cho ba thay đổi chạy cùng lúc. Bản đồ mẫu Anna có vòng lặp này.",
    ),
    16: Lesson(
        "Viết thứ bạn quan tâm vào giữa trang, thứ làm nó tăng bên trái, thứ làm nó giảm bên phải, "
        "rồi nối mũi tên theo hướng tác động. Đường nào quay về chỗ cũ là vòng lặp.",
        "Bắt đầu từ mục có nhiều mũi tên đi ra nhất.",
        "Trang bản đồ làm đúng các bước này và tự tìm vòng lặp.",
    ),
    17: Lesson(
        "Có bốn chỗ để tác động, yếu tới mạnh: lượng, thói quen, quy tắc, mục đích. Phần lớn công "
        "sức đổ vào chỗ yếu nhất.",
        "Hỏng hai lần ở một cấp thì lên cấp tiếp theo thay vì cố thêm.",
        "App khóa các cấp đã thất bại hai lần.",
    ),
}
