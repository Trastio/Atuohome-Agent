import re
from bs4 import BeautifulSoup
from src.scraper.selectors import Selectors


class ReviewParser:
    def parse_owner_name(self, card: BeautifulSoup) -> str:
        el = card.select_one(Selectors.OWNER_NAME)
        if el and el.text.strip():
            return el.text.strip()
        return ""

    def parse_model_name(self, card: BeautifulSoup) -> str:
        el = card.select_one(Selectors.MODEL_FULL_NAME)
        return el.text.strip() if el else ""

    def parse_purchase_date(self, card: BeautifulSoup) -> str | None:
        el = card.select_one(Selectors.PURCHASE_DATE)
        return el.text.strip() if el else None

    def parse_review_texts(self, card: BeautifulSoup) -> tuple[str, str]:
        boxes = card.select(Selectors.REVIEW_TEXT_BOXES)
        best_text = ""
        worst_text = ""
        if len(boxes) >= 1:
            p1 = boxes[0].select_one("div.text-con p")
            best_text = p1.text.strip() if p1 else ""
        if len(boxes) >= 2:
            p2 = boxes[1].select_one("div.text-con p")
            worst_text = p2.text.strip() if p2 else ""
        return best_text, worst_text

    def _extract_review_id(self, card: BeautifulSoup, counter: int) -> str:
        link = card.select_one("a[href*='koubei']")
        if link:
            match = re.search(r'/koubei/detail_(\d+)', link.get("href", ""))
            if match:
                return f"k_{match.group(1)}"
        return f"k_unknown_{counter}"

    def parse_card(self, card: BeautifulSoup, counter: int) -> dict:
        best, worst = self.parse_review_texts(card)
        owner = self.parse_owner_name(card)
        if not owner.strip():
            owner = f"匿名车主_{counter}"

        return {
            "review_id": self._extract_review_id(card, counter),
            "owner_id": owner,
            "model_full_name": self.parse_model_name(card),
            "purchase_date": self.parse_purchase_date(card),
            "best_review_text": best,
            "worst_review_text": worst,
        }

    def parse_review_list(self, html: str) -> list[dict]:
        soup = BeautifulSoup(html, "html.parser")
        cards = soup.select(Selectors.REVIEW_CARD)
        return [self.parse_card(card, i) for i, card in enumerate(cards)]

    def parse_total_pages(self, html: str) -> int:
        soup = BeautifulSoup(html, "html.parser")
        el = soup.select_one(Selectors.TOTAL_PAGES)
        if el:
            match = re.search(r'共(\d+)页', el.text)
            if match:
                return int(match.group(1))
        return 1
