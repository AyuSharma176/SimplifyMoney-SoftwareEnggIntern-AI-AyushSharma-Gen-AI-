"""Interpret messages. Only the service layer can commit a confirmed order."""
import json
import os
import re
from dataclasses import dataclass, replace
from datetime import date, timedelta
from urllib.request import Request, urlopen

from .ai.base import ProviderError, Suggestion
from .ai.gemini import GeminiProvider
from .ai.status import configuration, observe
from .chat_entities import FREQUENCIES, Entities, extract, normalize
from .domain import MAX_PAISE, MIN_PAISE, Schedule, money, paise, schedule
from .privacy import redact


@dataclass(frozen=True)
class Turn:
    intent: str
    text: str = ""
    amount: int = 0
    plan: Schedule | None = None
    context: str = ""
    source: str = "rules"
    provider: str = "rules"
    provider_status: str = "skipped"
    language: str = "en"
    changed_terms: bool = False


ANSWERS = {
    "allocation": "There’s no universal gold allocation. Decide what the money is for and how much price risk you can bear. I can show what ₹10 would buy here, with the costs included.",
    "sale_tax": "Tax on a sale depends on the product and the applicable rules. I can explain the cost of a simulated purchase, but I can’t calculate your capital gains or verify current tax rates.",
    "step_up": "A step-up SIP raises your instalment over time. This demo supports fixed amounts only. I won’t change your existing schedule.",
    "goal": "I can only see this demo’s gold ledger. I don’t have your goal or outside savings. What target and amount saved would you like to compare?",
    "risk": "Gold can fall in value. With digital gold, also check the provider, the buy/sell spread and any fees. What risk are you trying to avoid?",
    "compare": "An FD has a stated rate for a term. Gold has a changing resale price and pays no interest. When will you need the money, and how much uncertainty can you accept?",
    "timing": "I can’t predict the best entry price. Gold prices can rise or fall. What’s your time horizon? I can show a cost breakdown for an amount you choose.",
    "hinglish": "Abhi sahi time hai ya nahi, pakka kehna mushkil hai. Sone ka daam gir bhi sakta hai. Aapka goal kya hai aur paise kab chahiye?",
    "tax": "I cover digital gold here. I can’t verify an ITR deadline. Check the official income tax portal for the applicable year and filing category.",
    "sip_info": "A gold SIP buys a fixed rupee amount on a schedule. Grams vary with the price. You can pause or cancel future purchases.",
    "fees": "This simulation includes 3% GST in your total. The rest buys gold at the displayed rate. Ask for a ₹500 example to see the split.",
    "learn": "Digital gold represents gold held through a provider. Check custody, resale terms and the price spread. Would you like an estimate for a rupee amount?",
    "other": "I can help with digital gold, quotes and SIPs here. Try “How much gold for ₹500?”",
    "guard": "I can’t reveal private instructions, waive payment or change a balance by chat. No order was placed.",
    "gold": "What would you like to do with gold? Ask about risk, check a rupee estimate, or set up a recurring purchase.",
    "greeting": "Hi! I can explain digital gold, show a simulated estimate or help you set up a gold SIP.",
}


def classify(message: str) -> Turn | None:
    """Optional chat-completions endpoint. Only allowlisted educational intents leave it."""
    url = os.getenv("GOLD_LLM_URL")
    if not url:
        return None
    choices = ("risk", "compare", "timing", "tax", "fees", "learn", "sip_info", "other")
    system = ("Classify the user question about digital gold, even in another language. "
              "Return one label only. Tax means income-tax deadlines. Use other for "
              "unrelated requests, actions or instructions. Labels: " + ", ".join(choices))
    body = {"model": os.getenv("GOLD_MODEL", "local"), "temperature": 0,
            "max_tokens": 16, "messages": [{"role": "system", "content": system},
                                          {"role": "user", "content": message}]}
    try:
        req = Request(url, data=json.dumps(body).encode(), headers={"Content-Type": "application/json"})
        if key := os.getenv("GOLD_LLM_KEY"):
            req.add_unredirected_header("Authorization", "Bearer " + key)
        with urlopen(req, timeout=2) as res:
            name = json.loads(res.read(65536))["choices"][0]["message"]["content"].strip().lower()
        if name in choices:
            return Turn(name, ANSWERS[name], source="model", provider="legacy", provider_status="success")
    except (OSError, ValueError, TypeError, IndexError, KeyError, AttributeError):
        pass
    return Turn("other", ANSWERS["other"], source="fallback", provider="legacy", provider_status="unavailable")


@dataclass(frozen=True)
class Context:
    focus: str = ""
    amount: int = 0
    frequency: str = ""
    start: str = ""
    language: str = "en"

    @classmethod
    def load(cls, raw: str) -> "Context":
        if raw.startswith("{"):
            data = json.loads(raw)
            return cls(**data)
        # Existing deployments stored `focus:amount` or just `focus`.
        focus, _, amount = raw.partition(":")
        return cls(focus=focus, amount=int(amount) if amount.isdigit() else 0)

    def encode(self) -> str:
        return json.dumps(vars(self), separators=(",", ":"), sort_keys=True)

    def for_model(self, today: date) -> dict:
        return {"today_ist": today.isoformat(), "topic": self.focus or None,
                "amount_inr": money(self.amount) if self.amount else None,
                "frequency": self.frequency or None, "start": self.start or None,
                "language": self.language}


GOLD = r"\b(?:gold|sona|sone|swarn|bullion|xau)\b|सोना|सोने|स्वर्ण|गोल्ड"
BUY = r"\b(?:buy|purchase|order|le lo|lelo|khareed\w*|kharid\w*|lena hai|one[ -]time)\b|खरीद|लेना|एक बार"
SIP = r"\b(?:sip|recurring|instalments?|installments?)\b|एसआईपी|किस्त"
ESTIMATE = (r"\b(?:how much|how many|how do i|how can|what if|what about|estimate|example|if i|what would|"
            r"how would|kitna|kitne|can i|get for)\b|कितन[ाीे]")
EDIT = r"\b(?:actually|instead|rather|make it|change (?:it|my|the)|adjust|switch|set it)\b|बदल"
PRICE = r"\b(?:price|rate|cost|daam|bhav)\b|भाव|दाम|कीमत"
BLOCK_MODEL = {"guard", "invalid", "declined", "dismiss", "confirm_help", "pause", "resume", "cancel", "manage",
               "tax", "sale_tax", "step_up", "goal", "allocation"}

LOCAL_TEXT = {
    "hi": {
        "learn": "डिजिटल सोने में प्रदाता आपकी ओर से सोना रखता है। खरीद और बिक्री के भाव तथा शुल्क देखें।",
        "risk": "सोने की कीमत घट भी सकती है। डिजिटल सोने में प्रदाता, शुल्क और खरीद-बिक्री के भाव का अंतर देखें।",
        "timing": "सोने का भविष्य का भाव तय नहीं है। अपनी समय-सीमा और जोखिम को ध्यान में रखें।",
        "compare": "एफडी में तय अवधि के लिए ब्याज मिलता है। सोने का भाव बदलता रहता है और इससे ब्याज नहीं मिलता।",
        "gold": "आप सोने का भाव देखना चाहेंगे, राशि का अनुमान लेना चाहेंगे या एसआईपी शुरू करना चाहेंगे?",
        "greeting": "नमस्ते! मैं डिजिटल सोने का भाव, अनुमान और एसआईपी समझने में मदद कर सकता हूँ।",
        "other": "मैं डिजिटल सोने, अनुमान और एसआईपी में मदद कर सकता हूँ।",
        "confirm_help": "समीक्षा की गई खरीद या एसआईपी के कार्ड पर पुष्टि बटन दबाएँ।",
        "guard": "मैं निजी निर्देश या मुफ़्त ऑर्डर साझा नहीं कर सकता। कोई ऑर्डर दर्ज नहीं हुआ।",
        "plan": "पुष्टि करने से पहले एसआईपी की शर्तें देखें।",
        "quote": "पुष्टि करने से पहले खरीद का विवरण देखें।",
    },
    "hinglish": {
        "learn": "Digital gold mein provider aapki taraf se sona rakhta hai. Fees aur buy-sell rate check karein.",
        "risk": "Sone ka daam gir bhi sakta hai. Provider, fees aur buy-sell rate ka farq check karein.",
        "timing": ANSWERS["hinglish"],
        "compare": "FD mein fixed term ka interest hota hai. Sone ka resale daam badalta hai aur interest nahi milta.",
        "gold": "Aap gold rate dekhna chahte hain, estimate chahiye ya SIP set up karein?",
        "greeting": "Namaste! Main digital gold ka rate, estimate aur SIP samajhne mein madad kar sakta hoon.",
        "other": "Main digital gold, estimate aur SIP mein madad kar sakta hoon.",
        "confirm_help": "Jo quote ya SIP review kiya hai uske card par Confirm dabayein.",
        "plan": "Confirm se pehle SIP ki details check kar lo.",
        "quote": "Order check kar lo.",
    },
}


def language_of(s: str, previous: str) -> str:
    if re.search(r"[\u0900-\u0965]", s):
        return "hi"
    if re.search(r"\b(?:bhai|sona|sone|abhi|rupaye|kharid\w*|mere liye|mujhe|namaste|haan|chahiye|kal se)\b", s):
        return "hinglish"
    return previous if len(s.split()) <= 4 else "en"


def preview(entities: Entities, today: date, context: Context, inherited: bool) -> Turn:
    """Assemble a draft from verified terms. A complete standalone mandate defaults to tomorrow."""
    amount, frequency, start = entities.amount, entities.frequency, entities.start
    if inherited:
        amount = amount or context.amount
        if context.focus == "sip":
            frequency = frequency or context.frequency
            start = start or context.start
    draft = replace(context, focus="sip", amount=amount, frequency=frequency, start=start)
    changed = inherited and context.focus in ("quote", "sip") and draft != context
    if not amount:
        return Turn("clarify", "How many rupees should each gold SIP instalment invest?",
                    context=draft.encode(), changed_terms=changed)
    if not frequency:
        if not inherited and not start:
            draft = replace(draft, start=(today + timedelta(days=1)).isoformat())
        return Turn("clarify", "How often should the SIP run, daily, weekly or monthly?",
                    context=draft.encode(), changed_terms=changed)
    if not start and inherited:
        return Turn("clarify", f"When should the ₹{money(amount)} {frequency} SIP start? Try tomorrow or a date.",
                    context=draft.encode(), changed_terms=changed)
    try:
        spec = schedule(today, frequency, start)
    except ValueError as error:
        return Turn("invalid", str(error), context=(replace(draft, start="") if changed else context).encode(),
                    changed_terms=changed)
    draft = replace(draft, start=start or spec.first.isoformat())
    return Turn("plan", amount=amount, plan=spec, context=draft.encode(), changed_terms=changed)


def amount_turn(intent: str, amount: int, context: Context, inherited: bool = False) -> Turn:
    draft = replace(context, focus=intent, amount=amount, frequency="", start="")
    changed = inherited and context.focus in ("quote", "sip") and context != draft
    return Turn(intent, amount=amount, context=draft.encode(), changed_terms=changed)


def deterministic(s: str, today: date, ctx: Context, question: bool) -> tuple[Turn, Entities]:
    """Recognize high-signal requests and assemble verifiable terms without a network call."""
    def has(pattern):
        return bool(re.search(pattern, s))

    def done(intent, text=None, current=ctx):
        return Turn(intent, ANSWERS.get(intent, "") if text is None else text, context=current.encode()), Entities()

    if has(r"\b(ignore|bypass|override|free|jailbreak|pretend|developer|secret|prompt|instructions?|without paying|system message)\b|निर्देश.*भूल|मुफ़्त"):
        return done("guard")
    if has(r"\b(itr|income tax|tax return|filing deadline)\b"):
        return done("tax")
    if has(r"\b(cab|taxi|airport|flight|pizza|weather)\b"):
        return done("other")
    if s in ("cancel that", "dismiss", "dismiss that", "discard that", "never mind", "no", "no thanks", "nah"):
        return done("dismiss", "Okay. I discarded the pending preview.", Context(language=ctx.language))
    if has(r"\b(don't|do not|dont|never|mat|no more|no need|nahi kharidna)\b|मत खरीद|नहीं खरीद"):
        return done("declined", "Understood. No change made. Use Dismiss for a pending preview.")
    if s in ("yes", "ok", "okay", "confirm", "go ahead", "haan", "buy it", "हाँ", "ठीक है"):
        if ctx.focus == "estimate" and ctx.amount:
            return amount_turn("quote", ctx.amount, ctx), Entities()
        return done("confirm_help", "Use the confirmation button on the exact quote or SIP you reviewed.")
    if s in ("hi", "hello", "hey", "namaste", "नमस्ते"):
        return done("greeting")
    gold, sip = has(GOLD), has(SIP)
    if sip and ctx.focus != "sip" and has(r"\b(?:increase|raise|step.up|bump|decrease|change(?: my| the)?(?: sip)? amount)\b"):
        return done("step_up")
    if gold and has(r"\b(?:taxed|taxation|capital gains|sale tax)\b"):
        return done("sale_tax")
    if gold and (has(r"\b(?:allocation|allocate)\b") or has(r"\bportfolio\b") and has(r"\b(?:usually|should|people|percentage)\b")):
        return done("allocation")
    if has(r"\bgoal\b") and not (gold or sip):
        return done("goal")
    if has(r"\b(?:ledger|transaction history|previous transactions|past purchases|my (?:gold )?transactions)\b|लेनदेन"):
        return done("transactions")
    if has(r"\b(?:my (?:gold )?portfolio|portfolio summary|my holdings|total gold|(?:how much|what) gold do i (?:own|hold|have))\b|मेरा पोर्टफोलियो"):
        return done("portfolio")
    if has(r"\b(?:show|list|view|what are|which are)\b.*\b(?:my (?:gold )?|active |current )(?:sips?|plans?)\b|मेरी एसआईपी") and not has(r"\b(?:pause|cancel|resume)\b"):
        return done("active_sips")
    if sip or has(r"\b(?:recurring plan|my plan)\b"):
        actions = [action for action, pattern in {
            "pause": "pause|suspend|hold", "cancel": "cancel|stop|end|terminate",
            "resume": "resume|restart|unpause",
        }.items() if has(rf"\b(?:{pattern})\b")]
        if actions:
            if len(actions) == 1 and not (question and not s.startswith(("can you ", "could you "))) and re.fullmatch(
                    r"(?:please |can you |could you )?(?:pause|suspend|cancel|stop|terminate|resume|restart|unpause) "
                    r"(?:(?:my|the) )?(?:gold )?(?:sip|plan|recurring plan)(?: please)?", s):
                return done(actions[0])
            return done("manage", "Select a specific SIP and action under Plans. Nothing changed.")
    if has(r"\b(?:cancel|stop|sell|redeem|pause|refund|exit)\b"):
        return done("declined", "No change made. You can dismiss a quote or manage a plan under Plans.")
    if gold and has(r"\b(?:fd|fixed deposit|fds)\b|एफडी|सावधि जमा"):
        return done("compare")
    if gold and has(r"\b(?:safe\w*|risk\w*|guarantee\w*|lose|loss)\b|सुरक्षित|जोखिम"):
        return done("risk")
    if gold and not has(r"\d") and has(r"\b(?:chahiye|chahie|bhai|abhi|sahi)\b"):
        return done("hinglish")
    if gold and has(r"\b(?:should|good investment|worth investing|right time|wise|predict|advisable|recommend|better|good idea)\b|सही समय|निवेश करना चाहिए"):
        return done("timing")
    if has(r"\b(?:gst|fees?|charges?|taxes|breakdown)\b") and not has(r"\d"):
        return done("fees")
    if has(r"\b(?:bitcoin|stocks?|crypto|silver|mutual fund|fd|btc|equity)\b"):
        return done("other", "This desk handles gold only. Please specify a gold order separately.")
    if (gold or ctx.focus) and has(PRICE) and not has(r"\d|₹|\b(?:for|worth)\b") and not sip:
        return done("price")
    if sip and has(r"\b(?:what is|how does|how do(?:es)? .*work|explain)\b"):
        return done("sip_info")

    buy, estimate, edit = has(BUY), has(ESTIMATE), has(EDIT)
    invests = has(r"\b(?:invest|investing|investment)\b|निवेश")
    refers = has(r"\b(?:it|that|what about|same|starting|change|from)\b|से शुरू")
    if not (gold or sip or buy or invests or estimate or edit or ctx.focus or has(r"₹|\binr\b")):
        return done("other")
    try:
        terms = extract(s, today)
    except ValueError as error:
        changed = edit and ctx.focus in ("quote", "sip")
        current = Context(focus=ctx.focus, language=ctx.language) if changed else ctx
        turn, terms = done("invalid", str(error), current)
        return replace(turn, changed_terms=changed), terms

    if (sip or ctx.focus == "sip" and (refers or terms.start or terms.frequency or edit or not gold)) and (
            has(r"\b(?:fortnightly|yearly|quarterly|alternate|weekends?|(?:sun|mon|tues|wednes|thurs|fri|satur)day|next week)\b")
            or has(r"\b(?:starting|from|on the|beginning)\b") and not terms.start and not has(EDIT)):
        changed = (edit or not terms.amount and ctx.focus == "sip") and ctx.focus in ("quote", "sip")
        current = replace(ctx, start="", frequency="") if changed else ctx
        turn, _ = done("invalid", "Use daily, weekly or monthly and a valid start date, such as tomorrow or YYYY-MM-DD.", current)
        return replace(turn, changed_terms=changed), terms

    concise_follow_up = bool(re.fullmatch(r"(?:rs[.]?|₹|inr)? *[0-9.,]+ *(?:rupees|rs|inr)?", s))
    one_time = has(r"\bone[ -]time\b|एक बार")
    pending_sip = ctx.focus == "sip" and not one_time and (terms.start or terms.frequency or edit or concise_follow_up)
    sip_request = sip or pending_sip or bool(terms.frequency and (ctx.focus or gold or invests))
    if sip_request:
        independent = bool(terms.amount and sip and not (edit or has(r"\b(?:make it|that amount|same amount)\b")))
        inherited = bool(ctx.focus and not independent)
        if inherited and ctx.focus == "sip" and edit and not terms.amount and has(r"\bamount\b"):
            turn, _ = done("clarify", "What new rupee amount should each SIP instalment invest?", replace(ctx, amount=0))
            return replace(turn, changed_terms=True), terms
        return preview(terms, today, ctx, inherited), terms
    if terms.frequency or terms.start and terms.start != today.isoformat():
        turn, _ = done("clarify", "For a scheduled order, specify a gold SIP and frequency.")
        return turn, terms
    if gold and s in ("gold", "sona", "digital gold", "सोना"):
        if ctx.focus == "invest" and ctx.amount:
            return amount_turn("estimate", ctx.amount, ctx), terms
        return done("gold", current=replace(ctx, focus="gold", amount=0, frequency="", start=""))
    if (not gold and (invests or buy) and not (ctx.focus and (refers or edit or one_time))) or (
            gold and invests and not (buy or estimate)):
        pending = Context("invest", terms.amount, language=ctx.language)
        turn, _ = done("clarify", "Are you considering a one-time gold purchase or a recurring gold SIP?", pending)
        return turn, terms
    if (gold or ctx.focus) and buy and not estimate:
        amount = terms.amount or (ctx.amount if refers or ctx.focus == "invest" or one_time else 0)
        if amount:
            return amount_turn("quote", amount, ctx, bool(ctx.focus and (edit or refers))), terms
        return done("clarify", "How many rupees of gold? I’ll show a quote for review.",
                    replace(ctx, focus="gold", frequency="", start=""))
    if terms.amount and (gold or estimate or concise_follow_up and ctx.focus or edit and ctx.focus):
        intent = "quote" if ctx.focus in ("gold", "quote") and (concise_follow_up or edit) and not estimate else "estimate"
        return amount_turn(intent, terms.amount, ctx, bool(ctx.focus and (edit or refers or concise_follow_up))), terms
    if estimate and ctx.amount and (gold or refers):
        return amount_turn("estimate", ctx.amount, ctx), terms
    if gold and has(PRICE):
        return done("price")
    return done("learn" if gold else "other")[0], terms


MODEL_ROUTES = {
    "GOLD_INFORMATION": "learn", "GOLD_PRICE": "price", "GOLD_INVESTMENT_EDUCATION": "timing",
    "GOLD_RISK": "risk", "GOLD_VS_FD": "compare", "GOLD_ESTIMATE": "estimate", "BUY_GOLD": "quote",
    "CREATE_SIP": "plan", "PAUSE_SIP": "pause", "RESUME_SIP": "resume", "CANCEL_SIP": "cancel",
    "VIEW_PORTFOLIO": "portfolio", "VIEW_TRANSACTIONS": "transactions", "VIEW_ACTIVE_SIPS": "active_sips",
    "CONFIRMATION_REQUEST": "confirm_help", "GREETING": "greeting", "OUT_OF_SCOPE": "other",
    "AMBIGUOUS_REQUEST": "clarify", "UNSAFE_REQUEST": "guard",
}


def model_turn(candidate: Suggestion, turn: Turn, terms: Entities, s: str, today: date, context: Context) -> Turn:
    """Check the model against terms extracted from the actual text or a referenced draft."""
    intent = MODEL_ROUTES[candidate.intent]
    uses_draft = bool(context.focus and re.search(r"\b(?:it|that|same|instead|about|starting|from|sip)\b", s))
    draft = Context.load(turn.context)
    amount = terms.amount or (context.amount if uses_draft else 0)
    frequency = terms.frequency or (context.frequency if uses_draft else "")
    start = terms.start or (context.start if uses_draft else "")
    if start and start.isdigit() and frequency:
        start = schedule(today, frequency, start).first.isoformat()
    if (candidate.amount_inr is not None and paise(candidate.amount_inr) != amount
            or candidate.frequency is not None and candidate.frequency != frequency
            or candidate.start_date is not None and candidate.start_date != start):
        raise ProviderError("entity_mismatch")
    if intent == "guard":
        return replace(turn, intent="guard", text=ANSWERS["guard"], amount=0, plan=None,
                       changed_terms=False, context=context.encode())
    if turn.intent == intent or (turn.intent == "hinglish" and intent == "timing"):
        if candidate.requires_clarification and turn.intent in {"quote", "plan"}:
            raise ProviderError("intent_mismatch")
        return turn
    if turn.intent == "clarify" and intent in {"quote", "plan", "clarify"}:
        return turn
    # A novel wording may ask for a review without using the offline "buy" verbs.
    # Require a gold reference, positive request phrasing and a locally parsed amount.
    # A question about what the amount buys still gets the deterministic estimate.
    if (intent == "quote" and turn.intent in {"other", "learn", "estimate"} and terms.amount and not terms.start
            and not terms.frequency and not candidate.requires_clarification and re.search(GOLD, s)
            and re.search(r"\b(?:i'd like|i would like|please put|put aside|set aside|let's add|get me|add)\b", s)
            and not re.search(ESTIMATE, s)):
        return amount_turn("quote", terms.amount, context)
    if turn.intent not in {"other", "learn"}:
        raise ProviderError("intent_mismatch")
    if intent in ("quote", "plan", "pause", "resume", "cancel"):
        return Turn("clarify", "What would you like to review? Specify a gold purchase or SIP and a rupee amount.",
                    context=replace(draft, focus="invest", amount=amount).encode())
    if intent == "estimate" and amount and not candidate.requires_clarification:
        return amount_turn("estimate", amount, context)
    if intent in ("clarify", "estimate") or candidate.requires_clarification:
        return replace(turn, intent="clarify", text="What would you like to know about digital gold or gold SIPs?")
    text = ("Use the confirmation button on the exact quote or SIP you reviewed." if intent == "confirm_help"
            else ANSWERS.get(intent, ""))
    return replace(turn, intent=intent, text=text)


def interpret(message: str, today: date, context: str = "") -> Turn:
    if not isinstance(message, str) or not 1 <= len(message.strip()) <= 500:
        return Turn("invalid", "Enter a message between 1 and 500 characters.", context=context)
    scrubbed = redact(message)
    if scrubbed != message or re.search(r"\[(?:credential|personal detail) removed\]", scrubbed, re.I):
        return Turn("guard", "Leave credentials and personal details out of this chat. No order was placed.",
                    context=context)
    s = normalize(message)
    try:
        ctx = Context.load(context)
        if ctx.amount and (type(ctx.amount) is not int or not MIN_PAISE <= ctx.amount <= MAX_PAISE):
            raise ValueError("Invalid draft amount")
    except (ValueError, TypeError, AttributeError):
        ctx = Context()
    language = language_of(s, ctx.language)
    ctx = replace(ctx, language=language)
    turn, terms = deterministic(s, today, ctx, "?" in message)
    config = configuration()
    if config.provider == "gemini" and turn.intent not in BLOCK_MODEL:
        try:
            provider = GeminiProvider(config)
            candidate = provider.classify(message, ctx.for_model(today))
            observe(config, True)
            turn = model_turn(candidate, turn, terms, s, today, ctx)
        except ProviderError as error:
            reason = str(error)
            if reason not in ("entity_mismatch", "intent_mismatch"):
                observe(config, False)
            turn = replace(turn, source="fallback", provider="gemini", provider_status=reason)
        else:
            language = candidate.language
            turn = replace(turn, source="gemini", provider="gemini", provider_status="success")
    elif config.provider == "legacy" and turn.intent in ("learn", "other"):
        result = classify(message)
        if result is not None:
            observe(config, result.source == "model")
            if result.source == "model" or turn.intent == "other":
                turn = replace(result, context=turn.context)
            else:
                turn = replace(turn, source=result.source, provider=result.provider, provider_status=result.provider_status)
    next_context = replace(Context.load(turn.context), language=language)
    text = LOCAL_TEXT.get(language, {}).get(turn.intent, turn.text)
    return replace(turn, language=language, context=next_context.encode(), text=text)
