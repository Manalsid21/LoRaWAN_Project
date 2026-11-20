
"""Access to the project's OWL knowledge base using Owlready2.

This module reads asserted ontology data. It does not claim to run
an external Description Logic reasoner.
"""

from pathlib import Path

from owlready2 import get_ontology


class KnowledgeBase:
    """Read application and network constraints from the OWL ontology."""

    def __init__(self, path):
        self.path = Path(path).resolve()

        if not self.path.exists():
            raise FileNotFoundError(
                f"OWL knowledge base not found: {self.path}"
            )

        if not self.path.is_file():
            raise ValueError(
                f"OWL knowledge base path is not a file: {self.path}"
            )

        self.ontology = get_ontology(self.path.as_uri())

        try:
            with self.path.open("rb") as owl_file:
                self.ontology.load(fileobj=owl_file)
        except Exception as exc:
            raise RuntimeError(
                f"Could not load OWL ontology: {self.path}"
            ) from exc

    def _individual(self, name):
        """Retrieve an ontology individual by its local name."""

        entity = self.ontology.search_one(iri=f"*#{name}")

        if entity is None:
            raise ValueError(
                f"Required OWL individual not found: {name}"
            )

        return entity

    @staticmethod
    def _property_value(entity, property_name, individual_name):
        """Read and validate a single asserted data-property value."""

        values = getattr(entity, property_name, None)

        if not values:
            raise ValueError(
                f"OWL property '{property_name}' is missing "
                f"for individual '{individual_name}'"
            )

        if len(values) != 1:
            raise ValueError(
                f"Expected exactly one value for "
                f"'{individual_name}.{property_name}', "
                f"found {len(values)}"
            )

        return values[0]

    def query(self, application, minimum_sf=None):
        """Return the rules associated with an application.

        Parameters
        ----------
        application : str
            Application individual name, for example 'alarm'
            or 'telemetry'.

        minimum_sf : int, optional
            Additional minimum spreading factor required by
            the device. The effective value is the maximum
            of this value and the ontology coverage rule.

        Returns
        -------
        dict
            Application weight, project duty-cycle budget,
            and effective minimum spreading factor.
        """

        if not isinstance(application, str) or not application.strip():
            raise ValueError("Application name cannot be empty")

        entity = self._individual(application)

        budget = self._individual("EU868ProjectBudget")
        coverage = self._individual("HomogeneousCell")

        weight = float(
            self._property_value(
                entity,
                "criticality",
                application,
            )
        )

        duty_cycle = float(
            self._property_value(
                budget,
                "maximumDutyCycle",
                "EU868ProjectBudget",
            )
        )

        ontology_minimum_sf = int(
            self._property_value(
                coverage,
                "minimumSF",
                "HomogeneousCell",
            )
        )

        if weight <= 0:
            raise ValueError(
                f"Application weight must be positive: {application}"
            )

        if not 0 < duty_cycle <= 1:
            raise ValueError(
                f"Invalid project duty-cycle budget: {duty_cycle}"
            )

        if not 7 <= ontology_minimum_sf <= 12:
            raise ValueError(
                f"Invalid ontology minimum SF: {ontology_minimum_sf}"
            )

        if minimum_sf is not None:
            minimum_sf = int(minimum_sf)

            if not 7 <= minimum_sf <= 12:
                raise ValueError(
                    f"Invalid device minimum SF: {minimum_sf}"
                )

        effective_minimum_sf = max(
            ontology_minimum_sf,
            minimum_sf or ontology_minimum_sf,
        )

        return {
            "weight": weight,
            "duty_cycle": duty_cycle,
            "minimum_sf": effective_minimum_sf,
        }
