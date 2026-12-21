// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/**
 * @title SignetRegistry
 * @notice Immutable on-chain provenance registry for Signet media forensics.
 * @dev Privacy-by-design: stores only cryptographic hashes, AI spoof score (bps),
 *      verdict, timestamp, submitter address, and revocation status. Never stores raw media or PII.
 */
contract SignetRegistry {
    enum Verdict {
        UNVERIFIED,
        VERIFIED_AUTHENTIC,
        SYNTHETIC_DEEPFAKE,
        TAMPERED
    }

    struct MediaRecord {
        bytes32 mediaHash;
        bytes32 reportHash;
        uint16 aiSpoofScoreBps;
        Verdict verdict;
        uint64 timestamp;
        address submitter;
        bool revoked;
        bool exists;
    }

    uint16 public constant MAX_SCORE_BPS = 10_000;

    mapping(bytes32 => MediaRecord) private records;

    error ZeroHash();
    error AlreadyRegistered(bytes32 mediaHash);
    error InvalidScore(uint16 scoreBps);
    error NotRegistered(bytes32 mediaHash);
    error UnauthorizedRevoker();
    error AlreadyRevoked(bytes32 mediaHash);

    event MediaSealed(
        bytes32 indexed mediaHash,
        bytes32 indexed reportHash,
        uint16 aiSpoofScoreBps,
        Verdict verdict,
        uint64 timestamp,
        address indexed submitter
    );

    event RecordRevoked(
        bytes32 indexed mediaHash,
        address indexed revoker,
        uint64 timestamp,
        string reason
    );

    /**
     * @notice Anchor a new media forensic record on-chain. Reverts on duplicate mediaHash.
     */
    function sealMedia(
        bytes32 _mediaHash,
        bytes32 _reportHash,
        uint16 _aiSpoofScoreBps,
        Verdict _verdict
    ) external {
        if (_mediaHash == bytes32(0) || _reportHash == bytes32(0)) {
            revert ZeroHash();
        }
        if (records[_mediaHash].exists) {
            revert AlreadyRegistered(_mediaHash);
        }
        if (_aiSpoofScoreBps > MAX_SCORE_BPS) {
            revert InvalidScore(_aiSpoofScoreBps);
        }

        uint64 ts = uint64(block.timestamp);
        records[_mediaHash] = MediaRecord({
            mediaHash: _mediaHash,
            reportHash: _reportHash,
            aiSpoofScoreBps: _aiSpoofScoreBps,
            verdict: _verdict,
            timestamp: ts,
            submitter: msg.sender,
            revoked: false,
            exists: true
        });

        emit MediaSealed(_mediaHash, _reportHash, _aiSpoofScoreBps, _verdict, ts, msg.sender);
    }

    /**
     * @notice Look up an anchored media record by its SHA-256 mediaHash.
     */
    function verifyMedia(bytes32 _mediaHash) external view returns (MediaRecord memory) {
        return records[_mediaHash];
    }

    /**
     * @notice Mark an existing record as revoked. Only callable by the original submitter.
     */
    function revokeRecord(bytes32 _mediaHash, string calldata _reason) external {
        MediaRecord storage rec = records[_mediaHash];
        if (!rec.exists) {
            revert NotRegistered(_mediaHash);
        }
        if (msg.sender != rec.submitter) {
            revert UnauthorizedRevoker();
        }
        if (rec.revoked) {
            revert AlreadyRevoked(_mediaHash);
        }

        rec.revoked = true;
        emit RecordRevoked(_mediaHash, msg.sender, uint64(block.timestamp), _reason);
    }
}
