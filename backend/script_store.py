"""Small local script library. Only deliberate script saves are persisted."""

import json
import os
from datetime import datetime, timezone
from pathlib import Path
from tempfile import NamedTemporaryFile
from threading import RLock
from uuid import uuid4

PROJECT_ROOT = Path(__file__).resolve().parent.parent
SCRIPT_PATH = PROJECT_ROOT / "data" / "scripts.json"
DEMO = """Xin chào các bạn, chào mừng đến với phòng thu của chúng tôi!

Hôm nay, chúng ta sẽ cùng khám phá cách kể một câu chuyện thật tự nhiên trước khán giả. Hãy hít một hơi sâu, thả lỏng vai và bắt đầu bằng một nụ cười.

Năm 2026, công nghệ AI đang thay đổi cách chúng ta sáng tạo nội dung. Nhưng điều khiến người nghe ở lại chính là giọng nói và cảm xúc của bạn.

Hãy thử dành 100% sự chú ý cho một người đang lắng nghe. Khi nói đến một ý quan trọng, bạn có thể dừng lại một nhịp. Đừng vội lấp đầy khoảng lặng.

Một chiến lược Content Marketing hiệu quả bắt đầu từ câu hỏi rất đơn giản. Người xem sẽ mang theo điều gì sau buổi livestream này?

Trước giờ lên sóng, hãy đọc thử phần mở đầu, điều chỉnh cỡ chữ và chọn một tốc độ thật thoải mái. Giữ ánh mắt ngang tầm người nghe và nhấn nhẹ vào những từ khóa.

Nếu bạn lỡ quên một câu, cứ bình tĩnh. Hãy tìm lại ý chính, mỉm cười và tiếp tục như đang trò chuyện với một người bạn.

Cảm ơn các bạn đã đồng hành. Hẹn gặp lại trong chương trình tiếp theo!"""


def _script(title, text, script_id=None):
    return {"id": script_id or uuid4().hex, "title": title.strip() or "Untitled",
            "text": text, "updated_at": datetime.now(timezone.utc).isoformat()}


class ScriptStore:
    def __init__(self, path: Path = SCRIPT_PATH):
        self.path = path
        self.lock = RLock()

    def _write(self, scripts):
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with NamedTemporaryFile(dir=self.path.parent, encoding="utf-8",
                                mode="w", delete=False) as file:
            temp = Path(file.name)
            try:
                json.dump(scripts, file, ensure_ascii=False, indent=2)
                file.flush()
                os.fsync(file.fileno())
            except BaseException:
                file.close()
                temp.unlink(missing_ok=True)
                raise
        try:
            temp.replace(self.path)
        finally:
            temp.unlink(missing_ok=True)

    def list(self):
        with self.lock:
            if not self.path.exists():
                self._write([_script("Nghệ thuật nói trước ống kính", DEMO)])
            return json.loads(self.path.read_text(encoding="utf-8"))

    def save(self, title, text, script_id=None):
        with self.lock:
            items = self.list()
            if script_id is not None:
                items.pop(self._index(items, script_id))
            item = _script(title, text, script_id)
            self._write([item, *items])
            return item

    @staticmethod
    def _index(items, script_id):
        for i, item in enumerate(items):
            if item["id"] == script_id:
                return i
        raise KeyError(script_id)

    def delete(self, script_id):
        with self.lock:
            items = self.list()
            items.pop(self._index(items, script_id))
            self._write(items)
