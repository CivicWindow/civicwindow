package org.civicwindow.data.localstorage

// DRAFT (L329 Phase A). Written, never compiled. No migration code (version 1).

class RoomLocalStorage(private val dao: LocalStorageDao) : LocalStorage {

    override suspend fun storeJurisdiction(jurisdiction: Jurisdiction) {
        dao.storeJurisdictionRow(jurisdiction.name, jurisdiction.kind)
    }

    override suspend fun listJurisdictions(): List<Jurisdiction> =
        dao.listJurisdictions().map { Jurisdiction(name = it.name, kind = it.kind) }

    override suspend fun storeInterest(interest: Interest) {
        dao.insertInterest(InterestProfileEntity(interestKind = interest.kind, interestText = interest.text))
    }

    override suspend fun listInterests(): List<Interest> =
        dao.listInterests().map { Interest(kind = it.interestKind, text = it.interestText) }

    override suspend fun storeRecord(record: StoredRecord) {
        dao.storeRecordRows(record)
    }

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

    override suspend fun deleteAll() {
        dao.deleteAll()
    }

    private fun toRecord(
        artifact: SourceArtifactEntity,
        jurisdiction: JurisdictionEntity,
        item: AgendaItemEntity?,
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
    )
}
