"""Scraper de prueba (mock) para validar el flujo completo del MVP sin red."""

from scrapers.base import BaseScraper, Listing


class MockScraper(BaseScraper):
    """Devuelve 3 anuncios ficticios para probar filtros, almacenamiento y alertas."""

    name: str = "mock"

    def fetch_listings(self) -> list[Listing]:
        """Devuelve 1 habitación válida, 1 estudio con registro y 1 descarte."""
        return [
            Listing(
                id="mock-room-001",
                title="Bright student room near TU Delft",
                price=650.0,
                property_type="room",
                city="Delft",
                url="https://example.com/listings/mock-room-001",
                source=self.name,
                available_from="2027-02-01",
                registration=True,
                description=(
                    "14m2 furnished room, utilities included, registration possible."
                ),
            ),
            Listing(
                id="mock-studio-002",
                title="Independent studio in Rijswijk with registration",
                price=950.0,
                property_type="studio",
                city="Rijswijk",
                url="https://example.com/listings/mock-studio-002",
                source=self.name,
                available_from="2027-02-10",
                registration=True,
                description="Self-contained studio eligible for huurtoeslag.",
            ),
            Listing(
                id="mock-filtered-003",
                title="Cozy room in Delft (Female only, no registration)",
                price=620.0,
                property_type="room",
                city="Delft",
                url="https://example.com/listings/mock-filtered-003",
                source=self.name,
                available_from="2027-02-05",
                registration=False,
                description="Geen inschrijving mogelijk. Alleen vrouwen.",
            ),
        ]
