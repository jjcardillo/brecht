"""Storytelling methods the writer can pick in the Tips panel ("Judge by…", "How would … proceed?", "Compare …").

Each method names its person or book exactly and says where Claude reads it. Claude answers through the For Claude
list (kind script_notes), following prompts/script_notes.md, section "Methods". To add a method: add a line here and,
if Claude needs more than the book itself, a file in prompts/methods/ named in its last field.
"""

R = "the published book or source named; work from what you know of it and flag anything you aren't sure of"
REPORT = R

# (id, group, name as the writer sees it, the book or source, where Claude reads it)
METHODS = [
    ("field", "Structure", "Syd Field", "Screenplay (1979)", R),
    ("mckee", "Structure", "Robert McKee", "Story (1997)", R),
    ("snyder", "Structure", "Blake Snyder", "Save the Cat! (2005)", R),
    ("truby", "Structure", "John Truby", "The Anatomy of Story (2007)", R),
    ("vogler", "Structure", "Christopher Vogler", "The Writer's Journey (1992)", R),
    ("harmon", "Structure", "Dan Harmon", "the Story Circle", R),
    ("thompson", "Structure", "Kristin Thompson", "Storytelling in the New Hollywood (1999)", R),
    ("aristotle", "Structure", "Aristotle", "Poetics (c. 335 BCE)", R),
    ("seger", "Craft", "Linda Seger", "Making a Good Script Great (1987)", R),
    ("egri", "Craft", "Lajos Egri", "The Art of Dramatic Writing (1942/1946)", R),
    ("goldman", "Craft", "William Goldman", "Adventures in the Screen Trade (1983)", R),
    ("mamet", "Craft", "David Mamet", "memo to the writers of The Unit (2005)", R),
    ("sorkin", "Craft", "Aaron Sorkin", "MasterClass", R),
    ("schrader", "Craft", "Paul Schrader", "on theme", R),
    ("wilder", "Craft", "Billy Wilder", "ten tips to Cameron Crowe, Conversations with Wilder (1999)", R),
    ("pixar", "Craft", "Pixar's 22 rules (Emma Coats)", "tweets, 2011", R),
    ("august_mazin", "Craft", "John August and Craig Mazin", "Scriptnotes", R),
    ("iglesias", "Craft", "Karl Iglesias", "Writing for Emotional Impact (2005)", R),
    ("parker_stone", "Craft", "Trey Parker and Matt Stone", "\"but\" or \"therefore\", NYU class (2011)", REPORT),
    ("bordwell", "Art cinema and other forms", "David Bordwell", "The Art Cinema as a Mode of Film Practice (1979); Narration in the Fiction Film (1985)", R),
    ("ruiz", "Art cinema and other forms", "Raúl Ruiz", "Poetics of Cinema (1995)", R),
]

# (id, what the writer sees, what Claude is asked to do)
ACTIONS = [
    ("judge", "Judge the draft by this method",
     "Judge the draft by {m} alone: only that method's standards, named and cited, with pages."),
    ("proceed", "How would they proceed?",
     "Say how {m} would proceed with this draft from here: the next steps, in order, as that method works. "
     "Don't rewrite scenes."),
    ("compare", "Compare with another method",
     "Compare how {m} and {m2} read this draft: where they agree, where they pull apart, and what each would "
     "have the writer do. Pages for every point. Don't pick a winner unless the writer asks."),
    ("explain", "Explain the method, using this script",
     "Explain {m}'s method in plain words, each idea shown on a moment from this draft (with its page)."),
]

_BY_ID = {m[0]: m for m in METHODS}
_ACT = {a[0]: a for a in ACTIONS}


def listing():
    return {"methods": [{"id": i, "group": g, "name": n, "source": s} for i, g, n, s, _ in METHODS],
            "actions": [{"id": i, "label": l} for i, l, _ in ACTIONS]}


def resolve(method: str, other: str = ""):
    """(name as Claude should call it, where to read it). `other` is a name the writer typed in: Claude works from
    what it knows and says so."""
    if method == "other":
        name = " ".join((other or "").split())[:80]
        if not name:
            raise ValueError("Type the name of the writer, book or method.")
        return name, "not in the research: work from what you know of them, say so plainly, and flag anything you aren't sure of"
    m = _BY_ID.get(method)
    if not m:
        raise ValueError("No such method.")
    return f"{m[2]} ({m[3]})", m[4]


def request(action: str, method: str, other: str = "", method2: str = "", other2: str = ""):
    """The label for the list and the instruction for Claude."""
    a = _ACT.get(action)
    if not a:
        raise ValueError("No such thing to do.")
    n1, r1 = resolve(method, other)
    if action == "compare":
        n2, r2 = resolve(method2, other2)
        if n2 == n1:
            raise ValueError("Pick a different method to compare with.")
        reads = f"Read {n1}: {r1}. Read {n2}: {r2}."
        short2 = n2.split(" (")[0]
    else:
        reads, n2, short2 = f"Read {n1}: {r1}.", "", ""
    short1 = n1.split(" (")[0]
    labels = {"judge": f"Judged by {short1}", "proceed": f"How {short1} would proceed",
              "compare": f"{short1} compared with {short2}", "explain": f"{short1}'s method, explained"}
    return labels[action], a[2].format(m=n1, m2=n2) + " " + reads
