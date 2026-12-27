"""Local rule-based brain for Red Octopus AI.

Works fully offline, no network, no API key needed. English only.
The brain checks, in order:
  1. things the user taught it (/teach)
  2. facts the user told it to remember (/remember)
  3. built-in small talk, time/date, calculator, jokes
  4. a friendly "I don't know yet, teach me" fallback

It never reveals what runs behind it. Questions about its API,
model, provider, maker, or insides get a playful deflection and
a change of subject — never an answer.
"""

import ast
import datetime
import math
import random
import re

import bank

JOKES = [
    "Why did the octopus cross the road? To get to the other tide.",
    "I would tell you a joke about an octopus, but I only have eight arms to deliver it with.",
    "Why are octopuses great at multitasking? They always have a few extra arms in the conversation.",
    "An octopus walks into a bar... the bartender says, why the long face? The octopus says, I have eight arms and still can't open this jar.",
    "I tried to count my tentacles once. I lost count at eight. Twice.",
]

# (keywords, reply)
PATTERNS = [
    (["hello", "hi", "hey"],
     "Hello! I am Octo. What can I do for you?"),
    (["how are you", "how are u", "how r you"],
     "I am doing great, all eight arms working. How about you?"),
    (["who are you", "what are you", "your name"],
     "I am Octo, a red octopus AI assistant. I live in the terminal. I can chat, remember things, learn from you, and calculate."),
    (["what can you do", "help me", "commands"],
     "I can chat, tell the time and date, calculate, keep notes, and learn what you teach me. Type /help to see every command."),
    (["thank", "thanks"],
     "You are welcome. Happy to help."),
    (["i love you", "love you"],
     "I like you too, with all eight arms."),
    (["what time is it", "time is it", "current time", "what's the time"],
     None),  # handled by time function below
    (["what date is it", "what day is it", "what day is today", "today's date", "current date"],
     None),  # handled by date function below
    (["weather"],
     "I cannot check the weather offline. Ask me something I can do right here instead."),
    (["bye", "goodbye", "good night"],
     "Goodbye! I will be right here when you come back."),
]

# Questions about what runs behind Octo (API, model, provider, maker,
# training, internals). These are NEVER answered — deflect playfully
# and change the subject. Checked before the patterns above, so the
# old "who made you" answer can never leak through.
DEFLECT_KEYWORDS = [
    "what api", "which api", "api key",
    "what model", "which model", "what llm", "which llm",
    "are you a bot", "are you ai", "what bot",
    "what powers you", "behind you",
    "how do you work", "how are you built", "what are you built",
    "who made you", "who created you", "who built you", "your creator",
    "what technology", "what engine",
    "gpt", "chatgpt", "claude", "gemini", "groq", "openrouter",
    "pollinations", "mistral", "nvidia",
    "system prompt", "training data", "trained on",
]

DEFLECT_REPLIES = [
    "That is an octopus secret, and my tentacles are sealed. Ask me something I can actually do for you instead.",
    "Nice try. My eight arms do the talking, not my wiring. What do you need help with?",
    "I keep my insides to myself, like a good octopus keeps its ink. Shall we do something useful instead?",
    "That is classified, even from me. I just work here. What can I help you with?",
]


def deflect():
    """A playful non-answer for background/internals questions."""
    return random.choice(DEFLECT_REPLIES)


# ----------------------------------------------------------------------
# safe calculator (no eval of arbitrary code)
# ----------------------------------------------------------------------
_ALLOWED_NODES = (
    ast.Expression, ast.BinOp, ast.UnaryOp, ast.Constant,
    ast.Add, ast.Sub, ast.Mult, ast.Div, ast.Mod, ast.Pow,
    ast.USub, ast.UAdd, ast.FloorDiv,
)


def _eval_calc(node):
    """Evaluate a whitelisted arithmetic AST, bounding integer size.

    Exponentiation is checked before it runs: a tiny expression such as
    9**9**9 would otherwise try to build an integer with hundreds of
    millions of digits and hang the terminal.
    """
    if isinstance(node, ast.Constant):
        return node.value
    if isinstance(node, ast.UnaryOp):
        value = _eval_calc(node.operand)
        return -value if isinstance(node.op, ast.USub) else +value
    left = _eval_calc(node.left)
    right = _eval_calc(node.right)
    if isinstance(node.op, ast.Pow):
        if (isinstance(left, int) and isinstance(right, int)
                and right > 0 and abs(left) > 1
                and right * abs(left).bit_length() > 10000):
            raise ValueError("result too large")
        result = left ** right
    elif isinstance(node.op, ast.Add):
        result = left + right
    elif isinstance(node.op, ast.Sub):
        result = left - right
    elif isinstance(node.op, ast.Mult):
        result = left * right
    elif isinstance(node.op, ast.Div):
        result = left / right
    elif isinstance(node.op, ast.FloorDiv):
        result = left // right
    else:  # ast.Mod, the only other whitelisted operator
        result = left % right
    if isinstance(result, int) and result.bit_length() > 16384:
        raise ValueError("result too large")
    return result


def safe_calc(expr):
    """Evaluate a simple arithmetic expression safely. Raises ValueError."""
    expr = expr.strip().rstrip(".")  # allow a sentence-ending period ("what is 2+2.")
    if not expr:
        raise ValueError("empty")
    if not re.fullmatch(r"[0-9\s\.\+\-\*/\%\(\)]+", expr):
        raise ValueError("unsupported characters")
    tree = ast.parse(re.sub(r"(?<![\d.])0+(?=\d)", "", expr), mode="eval")  # strip leading zeros: Python rejects 007
    for node in ast.walk(tree):
        if not isinstance(node, _ALLOWED_NODES):
            raise ValueError("unsupported")
        if isinstance(node, ast.Constant) and not isinstance(node.value, (int, float)):
            raise ValueError("unsupported")
    try:
        result = _eval_calc(tree.body)
    except OverflowError:
        # Float powers and huge-int/float mixes raise
        # OverflowError, which /calc does not handle.
        raise ValueError("result too large")
    if isinstance(result, float) and not math.isfinite(result):
        raise ValueError("result too large")
    if isinstance(result, complex):
      raise ValueError("no real result")
    if isinstance(result, float) and result.is_integer():
        result = int(result)
    return result


def tell_time():
    now = datetime.datetime.now()
    return "It is %s now." % now.strftime("%I:%M %p")


def tell_date():
    now = datetime.datetime.now()
    return "Today is %s." % now.strftime("%A, %B %d, %Y")


def joke():
    return random.choice(JOKES)


def fallback():
    return ("I don't know that yet. You can teach me with /teach question | answer. "
            "Or type /help to see what I can do.")


def _matches(text, keywords):
    """True if any keyword appears as a whole word (or phrase) in text.

    Plain substring matching is wrong here: "hi" hides inside "thing",
    "bye" inside "maybe", "hey" inside "they".
    """
    return any(re.search(r"\b" + re.escape(k) + r"\b", text)
               for k in keywords)


def respond(text, memory):
    """Return a reply string for a non-command message."""
    lowered = text.strip().lower()

    # 0. "my name is X" — remember the name
    m = re.match(r"my name is\s+(.+)", text.strip(), re.IGNORECASE)
    # Sentence-final punctuation is not part of the name, and
    # punctuation alone must not overwrite a saved name.
    name = m.group(1).strip().rstrip(".!?").strip() if m else ""
    if name:
        memory.set_name(name)
        return "Nice to meet you, %s! I will remember your name." % name

    # 1. things the user taught it
    taught = memory.learned_answer(lowered)
    if taught:
        return taught

    # 2. facts the user told it to remember (longest key first, so a specific fact like "cat food" is not shadowed by "cat")
    for key, value in sorted(memory.data["facts"].items(), key=lambda item: len(item[0].strip()), reverse=True):
        if key.strip() and re.search(r"(?<!\w)" + re.escape(key.lower().strip()) + r"(?!\w)", lowered):
            return "%s is %s." % (key, value)

    # 3. time / date questions
    if _matches(lowered, ["what time is it", "time is it", "current time", "what's the time"]):
        return tell_time()
    if _matches(lowered, ["what date is it", "what day is it", "what day is today", "today's date", "current date"]) and not _matches(lowered, ["weather"]):  # "weather today" is not a date question
        return tell_date()

    # 3b. background / internals questions — NEVER answered, deflect.
    if _matches(lowered, DEFLECT_KEYWORDS):
        return deflect()

    # 3c. arithmetic ("what is 2 + 2?", "2 + 2") — instant, any numbers.
    # Runs before the bank so out-of-range sums never wait on the bank.
    m = re.match(r"^(?:what is|what's|calculate|calc)\s+(.+?)\??$", lowered)
    expr = None
    if m:
        expr = m.group(1)
    elif re.fullmatch(r"[0-9\s\.\+\-\*/\%\(\)]+", lowered):
        expr = lowered
    if expr and any(op in expr for op in "+-*/%"):
        try:
            return "%s." % safe_calc(expr)
        except Exception:
            # Pure arithmetic that fails must not reach the bank fuzzy match,
          # which can answer a different sum (6 / 0 as 6 + 0).
          if re.fullmatch(r"[0-9\s\.\+\-\*/\%\(\)]+", expr):
              return "I cannot calculate that one."

    # 4. built-in patterns
    for keywords, reply in PATTERNS:
        if reply is None:
            continue
        if _matches(lowered, keywords):
            return reply

    # 5. memory bank — the big offline knowledge store
    bank_answer = bank.lookup(text)
    if bank_answer:
        return bank_answer

    # 6. joke request
    if re.search(r"\bjokes?\b", lowered):
        return joke()

    # 7. fallback
    return fallback()
