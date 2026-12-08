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
    def normalize_row_triplets(row_data):
        if not row_data:
            return []
        normalized = []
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
