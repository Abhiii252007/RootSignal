"""Reproducible inputs and an independent answer key for offline evaluation."""

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import TypedDict

DEMO_EMAILS = {
    "citizen": "citizen@rootsignal.demo",
    "officer": "officer@rootsignal.demo",
    "admin": "admin@rootsignal.demo",
}
_CITIZEN_COUNT = 8
_SEED_ID_BASE = 1_000_000_000
_DEFAULT_AS_OF = date(2026, 11, 30)


class ReportFixture(TypedDict):
    id: int
    citizen_id: int
    department_id: int
    ward_id: int
    assignee_id: int | None
    text: str
    status: str
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class TransitionFixture(TypedDict):
    actor_id: int
    previous_status: str | None
    status: str
    created_at: datetime


@dataclass(frozen=True)
class DemoFixtures:
    reports: tuple[ReportFixture, ...]
    departments: dict[int, str]
    wards: dict[int, str]
    citizen_emails: dict[int, str]
    officer_id: int
    history_by_report_id: dict[int, tuple[TransitionFixture, ...]]
    cause_by_report_id: dict[int, str]
    repeat_of_by_report_id: dict[int, int]
    spike_labels: frozenset[tuple[str, str]]


@dataclass(frozen=True)
class _Scenario:
    cause: str
    department: str
    ward: int
    area: str
    english: tuple[str, ...]
    hindi: tuple[str, ...]
    spike: bool = False

    def describe(self, variant: int, language: str, place: str) -> str:
        if language == "hi":
            return f"वार्ड {self.ward}, {place}। {self.hindi[variant % len(self.hindi)]}"
        return f"Ward {self.ward}, {place}. {self.english[variant % len(self.english)]}"


_SCENARIOS = (
    _Scenario(
        "Faulty pump at Station 3", "Water Supply", 5, "Station 3 supply zone",
        (
            "No tap water came during the morning supply. Several homes have empty tanks.",
            "Water pressure dropped to a trickle. The upstairs taps have gone dry.",
            "The scheduled water supply stopped abruptly. Neighbours also report dry taps.",
            "The water line delivered a little water before the flow stopped again.",
        ),
        (
            "सुबह नलों में पानी नहीं आया। कई घरों की टंकियाँ खाली हैं।",
            "पानी का दबाव बहुत कम है। ऊपर की मंजिल तक पानी नहीं पहुँच रहा।",
            "तय समय पर जल आपूर्ति अचानक बंद हो गई। पड़ोस के नल भी सूखे हैं।",
            "नल में कुछ देर हल्का पानी आया और फिर धार पूरी तरह रुक गई।",
        ),
        spike=True,
    ),
    _Scenario(
        "Blocked drain on Main Road", "Drainage", 2, "Main Road",
        (
            "Rainwater is pooled over the road beside a clogged storm drain.",
            "The drain is backing up. Standing water smells and mosquitoes are gathering.",
            "Waterlogging covers the pavement and pedestrians have to walk in traffic.",
            "The roadside gully will not drain and dirty water is entering the lane.",
        ),
        (
            "बंद नाली के पास बारिश का पानी सड़क पर जमा है।",
            "नाली का पानी वापस आ रहा है। बदबू है और मच्छर बढ़ रहे हैं।",
            "फुटपाथ पर जलभराव है। पैदल चलने वाले सड़क पर उतर रहे हैं।",
            "सड़क किनारे की नाली से गंदा पानी गली में आ रहा है।",
        ),
        spike=True,
    ),
    _Scenario(
        "Skipped garbage truck route", "Solid Waste", 8, "Market collection route",
        (
            "The garbage truck missed its collection stop. Refuse is piling up.",
            "No waste pickup took place and the bags now smell outside the shops.",
            "Rubbish has been left at the pickup point and stray dogs are tearing open bags.",
            "The collection vehicle passed without emptying the bins along this route.",
        ),
        (
            "कचरा गाड़ी तय जगह पर नहीं आई। कूड़ा जमा हो रहा है।",
            "कचरा उठाने वाला वाहन नहीं आया और दुकानों के बाहर बदबू है।",
            "संग्रह स्थान पर कूड़ा पड़ा है। आवारा कुत्ते थैलियाँ फाड़ रहे हैं।",
            "कचरा गाड़ी इस रास्ते से निकली लेकिन डिब्बे खाली नहीं किए।",
        ),
    ),
    _Scenario(
        "Transformer overload", "Electricity", 3, "East substation service zone",
        (
            "The power cuts out repeatedly during evening peak hours.",
            "Voltage drops and lights flicker when neighbours start using appliances.",
            "Several houses lost electricity at once after a sharp voltage dip.",
            "The electricity supply keeps tripping, especially in the evening.",
        ),
        (
            "शाम के व्यस्त समय में बार-बार बिजली कट रही है।",
            "वोल्टेज गिरते ही घरों की बत्तियाँ झपकने लगती हैं।",
            "वोल्टेज अचानक गिरा और कई घरों की बिजली एक साथ चली गई।",
            "शाम को बिजली की आपूर्ति बार-बार बंद हो रही है।",
        ),
    ),
)

# Independent symptoms in the same departments make harder negative cases.
_OTHER_ISSUES = (
    ("A meter cover is missing.", "पानी के मीटर का ढक्कन गायब है।"),
    ("The public fountain button is stuck.", "सार्वजनिक फव्वारे का बटन अटक गया है।"),
    ("A valve handle is broken.", "पानी के वाल्व का हैंडल टूट गया है।"),
    ("The water bill shows a duplicate charge.", "पानी के बिल में शुल्क दो बार लगा है।"),
    ("A drain inspection cover rattles.", "नाली का ढक्कन आवाज कर रहा है।"),
    ("Paint has worn off the culvert warning sign.", "पुलिया के चेतावनी बोर्ड का रंग मिट गया है।"),
    ("A grate is loose beside the footpath.", "फुटपाथ के पास लोहे की जाली ढीली है।"),
    ("The new trench has no safety barrier.", "नई खाई के चारों ओर सुरक्षा घेरा नहीं है।"),
    ("A recycling container has a damaged hinge.", "रीसाइक्लिंग डिब्बे का कब्जा टूटा है।"),
    ("Please collect a discarded mattress.", "कृपया पुराना गद्दा उठवाएँ।"),
    ("The compost drop-off sign is missing.", "खाद संग्रह केंद्र का बोर्ड गायब है।"),
    ("Broken glass was dumped at the playground.", "खेल के मैदान में टूटा काँच पड़ा है।"),
    ("One streetlight stays on in daylight.", "एक सड़क की बत्ती दिन में भी जलती रहती है।"),
    ("A power pole has a damaged number plate.", "बिजली के खंभे की नंबर प्लेट टूटी है।"),
    ("The electrical cabinet door is unlatched.", "बिजली के बक्से का दरवाजा खुला है।"),
    ("The utility meter display is unreadable.", "बिजली मीटर की स्क्रीन पढ़ी नहीं जा रही है।"),
)
_OTHER_WARDS = (1, 4, 6, 7, 9, 10)
_PAIR_COUNTS = (2, 2, 2, 2, 2, 2, 3, 5)


def build_fixtures(as_of: date = _DEFAULT_AS_OF) -> DemoFixtures:
    """Build 400 reports through the last completed ISO week before as_of.

    The fixture foreign keys are local identities. seed_demo remaps those to
    database rows. The report IDs are identical in both contexts.
    """
    officer_id = _CITIZEN_COUNT + 1
    citizens = {1: DEMO_EMAILS["citizen"]}
    citizens.update(
        (number, f"resident{number:02d}@rootsignal.demo")
        for number in range(2, _CITIZEN_COUNT + 1)
    )
    departments = {
        department_id: scenario.department
        for department_id, scenario in enumerate(_SCENARIOS, start=1)
    }
    wards = {number: f"Ward {number}" for number in range(1, 11)}
    week_start = as_of - timedelta(days=as_of.weekday())
    first_week = week_start - timedelta(weeks=8)
    last_week = week_start - timedelta(weeks=1)
    reports: list[ReportFixture] = []
    histories: dict[int, tuple[TransitionFixture, ...]] = {}
    causes: dict[int, str] = {}
    repeats: dict[int, int] = {}
    spikes = set()

    def add_report(
        department_id: int, ward_id: int, citizen_id: int, content: str,
        created: datetime, status: str,
    ) -> int:
        # Permute IDs so order and adjacency do not encode the cause or pair.
        report_id = _SEED_ID_BASE + (len(reports) * 137 + 73) % 400 + 1
        steps = {
            "open": (),
            "in_progress": ("in_progress",),
            "resolved": ("in_progress", "resolved"),
            "reopened": ("in_progress", "resolved", "reopened"),
        }[status]
        transitions: list[TransitionFixture] = [
            {"actor_id": citizen_id, "previous_status": None, "status": "open",
             "created_at": created}
        ]
        change_offsets = (timedelta(hours=4), timedelta(days=1), timedelta(days=2))
        for next_status, offset in zip(steps, change_offsets):
            transitions.append({
                "actor_id": officer_id, "previous_status": transitions[-1]["status"],
                "status": next_status, "created_at": created + offset,
            })
        updated = transitions[-1]["created_at"]
        reports.append({
            "id": report_id, "citizen_id": citizen_id, "department_id": department_id,
            "ward_id": ward_id, "assignee_id": officer_id if steps else None,
            "text": content, "status": status, "created_at": created,
            "updated_at": updated, "resolved_at": updated if status == "resolved" else None,
        })
        histories[report_id] = tuple(transitions)
        return report_id

    for department_id, scenario in enumerate(_SCENARIOS, start=1):
        if scenario.spike:
            spikes.add((scenario.cause, last_week.isoformat()))
        for week_index, pair_count in enumerate(_PAIR_COUNTS):
            monday = datetime.combine(first_week + timedelta(weeks=week_index), time(8))
            count = (24 if week_index == 7 else 8) if scenario.spike else 10
            for pair in range(pair_count):
                variant = week_index + pair
                owner = (variant + department_id) % _CITIZEN_COUNT + 1
                place = f"{scenario.area}, Lane {week_index * 5 + pair + 1}"
                language = "hi" if variant % 3 == 1 else "en"
                followup_language = ("hi" if language == "en" else "en") if pair == 1 else language
                first = add_report(
                    department_id, scenario.ward, owner,
                    scenario.describe(variant, language, place), monday + timedelta(hours=pair),
                    "resolved",
                )
                repeat_owner = owner if pair % 2 == 0 else owner % _CITIZEN_COUNT + 1
                second = add_report(
                    department_id, scenario.ward, repeat_owner,
                    scenario.describe(variant + 1, followup_language, place),
                    monday + timedelta(days=4, hours=pair), "open",
                )
                causes[first] = causes[second] = scenario.cause
                repeats[second] = first

            for index in range(count - 2 * pair_count):
                variant = week_index + index
                content = scenario.describe(
                    variant, "hi" if variant % 3 == 0 else "en",
                    f"{scenario.area}, Block {index % 7 + 1}",
                )
                report_id = add_report(
                    department_id, scenario.ward, (variant + 1) % _CITIZEN_COUNT + 1,
                    content, monday + timedelta(days=index % 4, hours=index // 4),
                    "in_progress" if index % 5 == 0 else "open",
                )
                causes[report_id] = scenario.cause

    for index in range(80):
        week_index, slot = divmod(index, 10)
        ward_id = _OTHER_WARDS[index % len(_OTHER_WARDS)]
        issue_id = (index * 7) % len(_OTHER_ISSUES)
        english, hindi = _OTHER_ISSUES[issue_id]
        language = "hi" if index % 4 == 0 else "en"
        content = (
            f"वार्ड {ward_id}, परिसर {slot + 1}। {hindi}" if language == "hi"
            else f"Ward {ward_id}, Site {slot + 1}. {english}"
        )
        created = datetime.combine(first_week + timedelta(weeks=week_index), time(9))
        add_report(
            issue_id // 4 + 1, ward_id, index % _CITIZEN_COUNT + 1, content,
            created + timedelta(days=slot % 4, hours=slot),
            ("reopened", "resolved", "in_progress", "open")[index % 4],
        )

    return DemoFixtures(
        reports=tuple(sorted(reports, key=lambda report: (report["created_at"], report["id"]))),
        departments=departments, wards=wards, citizen_emails=citizens, officer_id=officer_id,
        history_by_report_id=histories, cause_by_report_id=causes, repeat_of_by_report_id=repeats,
        spike_labels=frozenset(spikes),
    )
