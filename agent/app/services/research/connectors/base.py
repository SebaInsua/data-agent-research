"""Real-data connector framework (T1 / S4).

Each provider returns a list of evidence dicts aligned with the
``ResearchEvidence`` fields (area, source, url, title, observation,
confidence, evidence_type, source_type, data_mode, source_metadata) and
NEVER raises into the research run: any failure is converted into a single
provenance-marked degraded evidence note. Real numbers appear only when
actually observed; nothing is fabricated.
"""
from datetime import datetime, timezone

# data_mode marking an evidence note whose source was unreachable/blocked.
DEGRADED_DATA_MODE = "degraded"


def utc_now_iso() -> str:
    """Current UTC timestamp as ISO-8601 string (matches worker convention)."""
    return datetime.now(timezone.utc).isoformat()


def make_evidence(
    area,
    source,
    url,
    title,
    observation,
    *,
    evidence_type,
    source_type,
    confidence="medium",
    data_mode=None,
    source_metadata=None,
    **extra,
) -> dict:
    """Build one evidence dict with the shared ResearchEvidence shape."""
    evidence = {
        "area": area,
        "source": source,
        "url": url,
        "title": title,
        "observation": observation,
        "collected_at": utc_now_iso(),
        "confidence": confidence,
        "evidence_type": evidence_type,
        "source_type": source_type,
        "data_mode": data_mode,
        "source_metadata": source_metadata,
    }
    evidence.update(extra)
    return evidence


class EvidenceProvider:
    """Base class for real-data connectors.

    Subclasses implement ``_collect``; ``collect`` guarantees that no
    exception escapes into the research run (S4): any error becomes one
    degraded, provenance-marked evidence note.
    """

    name = "base"
    evidence_type = "connector"
    source_type = "connector"

    def collect(self, area, market=None, target_segment=None,
                geography=None, language=None, evidence=None) -> list:
        """Collect evidence, degrading gracefully on any failure."""
        try:
            collected = self._collect(
                area,
                market=market,
                target_segment=target_segment,
                geography=geography,
                language=language,
                evidence=evidence,
            )
            return list(collected or [])
        except Exception as exc:  # never raise into the research run (S4)
            return [self.degraded(
                area,
                reason=type(exc).__name__,
                detail=str(exc)[:200],
            )]

    def _collect(self, area, market=None, target_segment=None,
                 geography=None, language=None, evidence=None) -> list:
        raise NotImplementedError

    def degraded(self, area, reason, detail="") -> dict:
        """Provenance-marked note stating the source was unavailable.

        Marks unavailability explicitly; reports no invented numbers.
        """
        observation = (
            f"{self.name}: source unavailable ({reason}); no real data was "
            f"collected and no numbers are reported."
        )
        if detail:
            observation = f"{observation} Detail: {detail}"
        return make_evidence(
            area,
            source=f"connector:{self.name}",
            url="",
            title=f"{self.name}: unavailable",
            observation=observation,
            evidence_type=self.evidence_type,
            source_type=self.source_type,
            confidence="low",
            data_mode=DEGRADED_DATA_MODE,
            source_metadata={
                "provider": self.name,
                "degraded": True,
                "reason": reason,
                "is_synthetic": False,
            },
        )


__all__ = ["DEGRADED_DATA_MODE", "EvidenceProvider", "make_evidence", "utc_now_iso"]