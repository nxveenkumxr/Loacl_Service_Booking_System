"""Management command to seed default service categories, services, and platform settings."""

from decimal import Decimal
from django.core.management.base import BaseCommand
from django.db import transaction

from home.models import PlatformSettings, Service, ServiceCategory


DEFAULT_CATEGORIES = [
    ("Plumbing", "Pipe repairs, leak fixing, tap installation, and drainage services.", "categories/plumbing.jpg", [
        ("Tap & Mixer Repair", "Fix leaking taps, mixers, and bathroom fittings.", Decimal("299.00"), 45),
        ("Pipe Leak & Drainage", "Locate and repair concealed or open pipe leaks.", Decimal("499.00"), 90),
    ]),
    ("Electrical", "Wiring, switchboards, fans, MCBs, and inverter installations.", "categories/electrical.jpg", [
        ("Switchboard & Wiring Fix", "Replace faulty switches, sockets, and wiring.", Decimal("249.00"), 45),
        ("Fan & Light Installation", "Install ceiling fans, exhaust fans, and LED fixtures.", Decimal("349.00"), 60),
    ]),
    ("AC Repair", "AC servicing, gas refill, split/window installation, and cooling issues.", "categories/ac_repair.jpg", [
        ("AC Foam Jet Service", "Deep indoor and outdoor unit cleaning.", Decimal("599.00"), 60),
        ("AC Gas Refill & Checkup", "Leak check and refrigerant top-up.", Decimal("1999.00"), 90),
    ]),
    ("Cleaning", "General home dusting, mopping, sofa, and glass cleaning.", "categories/cleaning.jpg", [
        ("Sofa & Carpet Cleaning", "Shampooing and vacuum extraction for upholstery.", Decimal("699.00"), 90),
    ]),
    ("Home Deep Cleaning", "Full-house sanitization, scrubbing, and deep stain removal.", "categories/home_deep_cleaning.jpg", [
        ("2BHK Full Deep Cleaning", "Complete bedroom, hall, kitchen, and bath sanitization.", Decimal("2999.00"), 240),
    ]),
    ("Painting", "Interior, exterior, waterproofing, and texture painting.", "categories/painting.jpg", [
        ("Interior Room Painting", "Wall putty, primer, and two-coat emulsion finish.", Decimal("2499.00"), 360),
    ]),
    ("Carpentry", "Furniture repair, door locks, hinges, and modular fittings.", "categories/carpentry.jpg", [
        ("Door Lock & Hinge Repair", "Fix hinges, latches, and wooden doors.", Decimal("349.00"), 60),
    ]),
    ("Appliance Repair", "Microwave, mixer, chimney, and geyser troubleshooting.", "categories/appliance_repair.jpg", [
        ("Geyser & Chimney Repair", "Thermostat, heating coil, and motor servicing.", Decimal("449.00"), 60),
    ]),
    ("Pest Control", "Cockroach, termite, ant, and bedbug herbal/gel treatments.", "categories/pest_control.jpg", [
        ("General Pest Control", "Odorless gel and spray treatment for 2BHK.", Decimal("899.00"), 75),
    ]),
    ("Water Purifier Service", "Filter replacement, TDS check, and purifier tune-ups.", "categories/water_purifier.jpg", [
        ("Purifier Annual Tune-Up", "Pre-filter and sediment filter inspection.", Decimal("399.00"), 45),
    ]),
    ("Washing Machine Repair", "Front-load and top-load drum, drain, and PCB repairs.", "categories/washing_machine_repair.jpg", [
        ("Washing Machine Checkup", "Drain pump, spin motor, and error diagnosis.", Decimal("399.00"), 60),
    ]),
    ("Refrigerator Repair", "Single/double-door cooling, thermostat, and compressor repair.", "categories/refrigerator_repair.jpg", [
        ("Refrigerator Cooling Repair", "Thermostat, relay, and gas inspection.", Decimal("449.00"), 60),
    ]),
    ("Bathroom Cleaning", "Tile descaling, sanitization, and hard-water stain removal.", "categories/bathroom_cleaning.jpg", [
        ("1 Bathroom Deep Clean", "Machine scrubbing and disinfection.", Decimal("449.00"), 60),
    ]),
    ("Kitchen Cleaning", "Chimney exterior, tile degreasing, and cabinet cleaning.", "categories/kitchen_cleaning.jpg", [
        ("Full Kitchen Degreasing", "Oil stain removal for tiles, sink, and counters.", Decimal("999.00"), 120),
    ]),
    ("RO Service", "RO membrane, sediment, carbon filter kit replacement.", "categories/ro_service.jpg", [
        ("RO Complete Filter Kit", "Membrane and 3-stage filter replacement.", Decimal("1499.00"), 60),
    ]),
    ("Other Services", "Custom home maintenance and handyman assistance.", "categories/other_services.jpg", [
        ("General Handyman Visit", "Drilling, curtain rods, wall mounting, and odd jobs.", Decimal("299.00"), 60),
    ]),
]


class Command(BaseCommand):
    help = "Seed default HomeService categories, services, and platform settings."

    @transaction.atomic
    def handle(self, *args, **options):
        PlatformSettings.get_solo()
        cat_created = 0
        svc_created = 0

        for idx, (cat_name, cat_desc, img_path, services) in enumerate(DEFAULT_CATEGORIES, start=1):
            category, created = ServiceCategory.objects.get_or_create(
                name=cat_name,
                defaults={
                    "description": cat_desc,
                    "image": img_path,
                    "display_order": idx,
                    "is_active": True,
                },
            )
            if created:
                cat_created += 1
            for svc_name, svc_desc, price, duration in services:
                _, s_created = Service.objects.get_or_create(
                    category=category,
                    name=svc_name,
                    defaults={
                        "description": svc_desc,
                        "starting_price": price,
                        "estimated_duration_minutes": duration,
                        "image": img_path,
                        "is_active": True,
                    },
                )
                if s_created:
                    svc_created += 1

        self.stdout.write(
            self.style.SUCCESS(
                f"Seeded platform: {cat_created} categories created, {svc_created} services created."
            )
        )
