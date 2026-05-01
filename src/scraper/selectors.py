class Selectors:
    """汽车之家口碑页面 DOM 选择器映射。页面结构变更时只需修改此文件。"""

    REVIEW_LIST = "div.kb-list"
    REVIEW_CARD = "div.kb-con"
    OWNER_NAME = "div.kb-user-info a.name"
    MODEL_FULL_NAME = "div.kb-car-info a.car-name"
    PURCHASE_DATE = "div.kb-car-info span.date"
    BEST_REVIEW = "div.kb-text div.text-box div.text-con p"
    REVIEW_TEXT_BOXES = "div.kb-text div.text-box"
    EXPAND_BTN = "a.more-text"
    NEXT_PAGE = "div.page a.page-item-next"
    TOTAL_PAGES = "div.page span.page-item-info"
    SEARCH_RESULTS = "a.search-result-item"
