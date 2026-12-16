"""サイトから取得した表示文字列を、シート出力用の表記に揃える。"""

import re


class TextNormalizer:
    @staticmethod
    def normalize_place_text(text):
        if not text:
            return ""
        value = re.sub(r"\d+面", "", str(text))
        repl = {
            "公園・施設：": "",
            "公園：": "",
            "公園:": "",
            "猿江恩賜公園": "猿江",
            "光が丘公園": "光",
            "舎人公園": "舎人",
            "芝公園": "芝",
            "テニス（人工芝）": "",
            "人工芝": "",
            "テニス": "",
        }
        for source_text, replacement in repl.items():
            value = value.replace(source_text, replacement)
        value = re.sub(r"\s+", "", value)
        return value.replace("面", "")

    @staticmethod
    def normalize_date_text(text):
        if not text:
            return ""
        value = str(text)
        value = value.translate(str.maketrans("０１２３４５６７８９／", "0123456789/"))
        match = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日", value)
        if match:
            return f"{int(match.group(1))}/{int(match.group(2))}"
        match = re.search(r"(\d{4})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{1,2})", value)
        if match:
            return f"{int(match.group(2))}/{int(match.group(3))}"
        match = re.search(r"(\d{1,2})\s*[/-]\s*(\d{1,2})", value)
        if match:
            return f"{int(match.group(1))}/{int(match.group(2))}"
        nums = [int(number) for number in re.findall(r"\d{1,4}", value)]
        if len(nums) >= 3 and any(number >= 1000 for number in nums):
            rest = []
            year_dropped = False
            for number in nums:
                if not year_dropped and number >= 1000:
                    year_dropped = True
                    continue
                rest.append(number)
            if len(rest) >= 2:
                return f"{rest[0]}/{rest[1]}"
        if len(nums) >= 2:
            return f"{nums[0]}/{nums[1]}"
        return value.strip()

    @staticmethod
    def normalize_time_text(text):
        if not text:
            return ""
        value = str(text)
        value = value.translate(str.maketrans("０１２３４５６７８９：", "0123456789:"))
        value = value.replace("時", ":").replace("分", "")
        value = value.replace("～", "-").replace("−", "-").replace("―", "-")
        matches = re.findall(r"(\d{1,2}):(\d{2})", value)
        if len(matches) >= 2:
            (h1, m1), (h2, m2) = matches[0], matches[1]
            return f"{int(h1):02d}:{int(m1):02d}-{int(h2):02d}:{int(m2):02d}"
        nums = re.findall(r"\d{1,2}", value)
        if len(nums) >= 2:
            return f"{int(nums[0]):02d}:00-{int(nums[1]):02d}:00"
        return value.strip()

    @staticmethod
    def normalize_limit_text(text):
        if not text:
            return ""
        value = str(text)
        value = value.replace("一時停止期間：", "")
        value = value.replace("年", "/").replace("月", "/").replace("日", "")
        value = re.sub(r"\s+", "", value)
        return value

    @staticmethod
    def normalize_iso_date(text):
        """4桁の年を含む日付文字列から YYYY-MM-DD を取り出す。年がなければ空文字を返す。"""
        if not text:
            return ""
        value = str(text).translate(str.maketrans("０１２３４５６７８９／－", "0123456789/-"))
        m_jp = re.search(r"(\d{4})\s*年\s*(\d{1,2})\s*月\s*(\d{1,2})\s*日", value)
        if m_jp:
            return f"{int(m_jp.group(1)):04d}-{int(m_jp.group(2)):02d}-{int(m_jp.group(3)):02d}"
        m_md_y = re.search(r"(\d{1,2})\s*月\s*(\d{1,2})\s*日[^\d]*(\d{4})\s*年", value)
        if m_md_y:
            return f"{int(m_md_y.group(3)):04d}-{int(m_md_y.group(1)):02d}-{int(m_md_y.group(2)):02d}"
        m_iso = re.search(r"(\d{4})\s*[/-]\s*(\d{1,2})\s*[/-]\s*(\d{1,2})", value)
        if m_iso:
            return f"{int(m_iso.group(1)):04d}-{int(m_iso.group(2)):02d}-{int(m_iso.group(3)):02d}"
        return ""

    @staticmethod
    def resolve_date_for_target_ym(text, target_ym):
        """表示日付(M/D等)と対象月(YYYY-MM)から照合用の YYYY-MM-DD を復元する（年またぎ対応）。"""
        raw = str(text or "").strip()
        if not raw:
            return ""
        explicit = TextNormalizer.normalize_iso_date(raw)
        if explicit:
            return explicit
        ym_m = re.match(r"^(\d{4})-(\d{2})$", str(target_ym or "").strip())
        if not ym_m:
            return raw
        ym_year = int(ym_m.group(1))
        ym_month = int(ym_m.group(2))
        norm_md = TextNormalizer.normalize_date_text(raw)
        md_m = re.fullmatch(r"(\d{1,2})/(\d{1,2})", norm_md)
        if not md_m:
            return raw
        mon = int(md_m.group(1))
        day = int(md_m.group(2))
        if not (1 <= mon <= 12 and 1 <= day <= 31):
            return raw
        year = ym_year
        if ym_month == 1 and mon == 12:
            year = ym_year - 1
        elif ym_month == 12 and mon == 1:
            year = ym_year + 1
        return f"{year:04d}-{mon:02d}-{day:02d}"

    @staticmethod
    def normalize_row_triplets(row_data):
        if not row_data:
            return []
        normalized = []
        sentinel_values = {"ログイン不可", "一時停止期間中", "取得失敗", "読取失敗"}
        if len(row_data) > 1 and str(row_data[1]).strip() in sentinel_values:
            return [str(cell).strip() for cell in row_data]
        for idx, cell in enumerate(row_data):
            if idx == 0:
                normalized.append(str(cell).strip())
                continue
            pos = (idx - 1) % 3
            if pos == 0:
                normalized.append(TextNormalizer.normalize_date_text(cell))
            elif pos == 1:
                normalized.append(TextNormalizer.normalize_time_text(cell))
            else:
                normalized.append(TextNormalizer.normalize_place_text(cell))
        return normalized
