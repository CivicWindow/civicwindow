package org.civicwindow.data.localstorage

import kotlinx.coroutines.flow.Flow
import kotlinx.coroutines.flow.distinctUntilChanged

// L340, part J; L333 adds the retrieval log, L311 the chosen places. STORAGE_DESIGN.md says what
// is tested and what isn't. No migration code (version 1).
//
// L333: the constructor takes a third parameter, the FetchEventDao, and the class also implements
// RetrievalLog. LocalStorageTest.kt and RecordFilterTest.kt are changed to match. See
// OUTCOMES_DESIGN.md.

class RoomLocalStorage(
    private val dao: LocalStorageDao,
    private val filterDao: FilterDao,
    private val fetchEventDao: FetchEventDao
) : LocalStorage,
    RetrievalLog {

    override suspend fun storeJurisdiction(jurisdiction: Jurisdiction) {
        dao.storeJurisdictionRow(jurisdiction.name, jurisdiction.kind)
    }

    override suspend fun listJurisdictions(): List<Jurisdiction> =
        dao.listJurisdictions().map { Jurisdiction(name = it.name, kind = it.kind) }

    override suspend fun choosePlace(place: Jurisdiction) {
        dao.storeChosenPlaceRow(ChosenPlaceEntity(name = place.name, kind = place.kind))
    }

    override suspend fun listChosenPlaces(): List<Jurisdiction> =
        dao.listChosenPlaces().map { Jurisdiction(name = it.name, kind = it.kind) }

    override suspend fun storeInterest(interest: Interest): String {
        validateInterest(interest)
        val rowId = dao.insertInterest(
            InterestProfileEntity(interestKind = interest.kind, interestText = interest.text)
        )
        return rowId.toString()
    }

    override suspend fun listInterests(): List<StoredInterest> = dao.listInterests().map {
        StoredInterest(id = it.id.toString(), kind = it.interestKind, text = it.interestText)
    }

    override suspend fun changeInterest(id: String, interest: Interest): Boolean {
        validateInterest(interest)
        val rowId = rowIdOf(id) ?: return false
        val row = InterestProfileEntity(
            id = rowId,
            interestKind = interest.kind,
            interestText = interest.text
        )
        return dao.updateInterest(row) > 0
    }

    override suspend fun removeInterest(id: String): Boolean {
        val rowId = rowIdOf(id) ?: return false
        return dao.deleteInterest(rowId) > 0
    }

    override suspend fun storeRecord(record: StoredRecord) {
        validateNewRecord(record)
        dao.storeRecordRows(record)
    }

    override suspend fun storeRetrieval(event: FetchEvent, records: List<StoredRecord>): Long {
        validateRetrieval(event, records)
        return dao.storeRetrievalRows(toEntity(event), records)
    }

    override suspend fun recordOutcome(event: FetchEvent): Long {
        validateOutcomeOnly(event)
        return dao.insertFetchEvent(toEntity(event))
    }

    override suspend fun sourceStatus(
        sourceKey: String,
        now: String,
        staleAfterSeconds: Long
    ): SourceStatus =
        computeSourceStatus(sourceKey, listOutcomes(sourceKey), now, staleAfterSeconds)

    override suspend fun listSourceStatuses(
        now: String,
        staleAfterSeconds: Long
    ): List<SourceStatus> = fetchEventDao.listAll()
        .map { toEvent(it) }
        .groupBy { it.sourceKey }
        .map { (key, events) -> computeSourceStatus(key, events, now, staleAfterSeconds) }

    override fun newestEvent(): Flow<Long?> = fetchEventDao.newestEventId().distinctUntilChanged()

    // The time given as `now` and the threshold do not change which event was the last success.
    override suspend fun lastSuccess(sourceKey: String): String? =
        computeSourceStatus(sourceKey, listOutcomes(sourceKey), ANY_TIME, 0).lastSuccessAt

    override suspend fun listOutcomes(sourceKey: String): List<FetchEvent> =
        fetchEventDao.listForSource(sourceKey).map { toEvent(it) }

    override suspend fun sourceKeyOfEvent(fetchEventId: Long?): String? =
        fetchEventId?.let { fetchEventDao.sourceKeyOf(it) }

    override suspend fun listRecords(): List<StoredRecord> {
        val jurisdictions = dao.listJurisdictions().associateBy { it.id }
        val items = dao.listAgendaItems().groupBy { it.sourceArtifactId }
        val records = mutableListOf<StoredRecord>()
        for (artifact in dao.listSourceArtifacts()) {
            val jurisdiction = jurisdictions[artifact.jurisdictionId] ?: continue
            val artifactItems = items[artifact.id].orEmpty()
            if (artifactItems.isEmpty()) {
                records.add(toRecord(artifact, jurisdiction, null))
            } else {
                for (item in artifactItems) {
                    records.add(toRecord(artifact, jurisdiction, item))
                }
            }
        }
        return records
    }

    override suspend fun filterRecords(filter: RecordFilter): List<StoredRecord> =
        filterDao.filterByJurisdiction(filter.jurisdictionName).map { row ->
            StoredRecord(
                municipality = row.municipality,
                sourceId = row.sourceId,
                sourceLink = row.sourceLink,
                retrievedAt = row.retrievedAt,
                contentHash = row.contentHash,
                jurisdictionKind = row.jurisdictionKind,
                itemIdentifier = row.itemIdentifier,
                title = row.title,
                text = row.text,
                fetchEventId = row.fetchEventId
            )
        }

    override suspend fun deleteAll() {
        dao.deleteAll()
    }

    // Null for a text that this module never gives out. "01" and "+1" read as the number 1, but
    // they are not the identifier "1".
    private fun rowIdOf(id: String): Long? = id.toLongOrNull()?.takeIf { it.toString() == id }

    private fun toRecord(
        artifact: SourceArtifactEntity,
        jurisdiction: JurisdictionEntity,
        item: AgendaItemEntity?
    ): StoredRecord = StoredRecord(
        municipality = jurisdiction.name,
        sourceId = artifact.sourceId,
        sourceLink = artifact.sourceUrl,
        retrievedAt = artifact.retrievedAt,
        contentHash = artifact.contentHash,
        jurisdictionKind = jurisdiction.kind,
        itemIdentifier = item?.itemIdentifier,
        title = item?.title,
        text = item?.text,
        fetchEventId = artifact.fetchEventId
    )

    private fun toEntity(event: FetchEvent): FetchEventEntity = FetchEventEntity(
        sourceKey = event.sourceKey,
        finishedAt = event.finishedAt,
        outcome = event.outcome.name,
        failureClass = event.failureClass,
        recordCount = event.recordCount,
        rejectedCount = event.rejectedCount
    )

    private fun toEvent(row: FetchEventEntity): FetchEvent = FetchEvent(
        sourceKey = row.sourceKey,
        finishedAt = row.finishedAt,
        outcome = RetrievalOutcome.valueOf(row.outcome),
        failureClass = row.failureClass,
        recordCount = row.recordCount,
        rejectedCount = row.rejectedCount
    )

    private companion object {
        const val ANY_TIME = "2000-01-01T00:00:00Z"
    }
}
