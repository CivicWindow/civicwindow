"""The 15 interests of the matcher baseline: made up, and provisional.

The interest-profile contract (issue #65) does not exist yet. The fields below stand
in for it, and this file is the only one that knows them: when the contract exists,
this file changes and no other. No text comes from a person.
"""

STATUS = "provisional"
FIELDS = ("interest_id", "topic", "names", "text")
# The parts that an interest can name. A record that gets a named part wrong is a
# near-match. A part that is not named cannot be wrong.
PARTS = ("place", "time", "body")

# topic is an id of ml/taxonomy/civic-topics-v0.md. names lists the parts that the
# text names.
INTERESTS = (
    {
        "interest_id": "i01",
        "topic": "housing",
        "names": ("place",),
        "text": "More affordable homes for people with low incomes in Austin",
    },
    {
        "interest_id": "i02",
        "topic": "housing",
        "names": ("place", "body"),
        "text": (
            "City council votes on tenant protections and eviction rules in Seattle"
        ),
    },
    {
        "interest_id": "i03",
        "topic": "zoning",
        "names": ("place",),
        "text": "Rezoning requests that allow taller or denser buildings in Charlotte",
    },
    {
        "interest_id": "i04",
        "topic": "zoning",
        "names": ("place", "body"),
        "text": "City council changes to permitted land uses and variances in Atlanta",
    },
    {
        "interest_id": "i05",
        "topic": "transportation",
        "names": ("place",),
        "text": "Safer street crossings and lower speed limits in Madison",
    },
    {
        "interest_id": "i06",
        "topic": "transportation",
        "names": ("place", "time"),
        "text": "Bus route and transit service changes in Seattle in 2026",
    },
    {
        "interest_id": "i07",
        "topic": "utilities",
        "names": ("place",),
        "text": "Water and sewer rates and pipe repairs in Miami-Dade County",
    },
    {
        "interest_id": "i08",
        "topic": "utilities",
        "names": ("place", "time"),
        "text": "Changes to trash and recycling collection in Austin in 2026",
    },
    {
        "interest_id": "i09",
        "topic": "taxes",
        "names": ("place", "time"),
        "text": "Property tax rate and assessments in Wake County for 2026",
    },
    {
        "interest_id": "i10",
        "topic": "taxes",
        "names": ("place", "body"),
        "text": (
            "Commissioners court decisions on bond measures and special levies "
            "in Harris County"
        ),
    },
    {
        "interest_id": "i11",
        "topic": "schools",
        "names": ("place", "body"),
        "text": (
            "School board decisions on attendance boundaries and school buildings "
            "in Houston"
        ),
    },
    {
        "interest_id": "i12",
        "topic": "schools",
        "names": ("body",),
        "text": "School board votes on reading programs and preschool classes",
    },
    {
        "interest_id": "i13",
        "topic": "public_space",
        "names": ("place",),
        "text": "Upkeep and rules for parks and public libraries in Seminole County",
    },
    {
        "interest_id": "i14",
        "topic": "development",
        "names": ("place",),
        "text": "Large building projects, site plans and demolitions in Madison",
    },
    {
        "interest_id": "i15",
        "topic": "local_services",
        "names": ("place",),
        "text": "Public safety, emergency response and animal services in Charlotte",
    },
)


def as_pairs() -> list[tuple[str, str]]:
    """Return the (interest_id, interest_text) pairs that the pair builder takes."""
    return [(row["interest_id"], row["text"]) for row in INTERESTS]
