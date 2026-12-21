// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/**
 * @title SignetMerkleBatch
 * @notice Additive batch provenance contract using sorted-pair keccak256 Merkle proofs
 *         with optional parentRoot chaining for C2PA-style ingredient lineage.
 *         Does not modify SignetRegistry.sol.
 */
contract SignetMerkleBatch {
    struct BatchRecord {
        bytes32 merkleRoot;
        uint32 leafCount;
        uint64 timestamp;
        address submitter;
        bytes32 parentRoot;
        bool exists;
    }

    mapping(bytes32 => BatchRecord) private _batches;

    event BatchSealed(
        bytes32 indexed merkleRoot,
        uint32 leafCount,
        address indexed submitter,
        bytes32 parentRoot,
        uint64 timestamp
    );

    error ZeroRoot();
    error EmptyBatch();
    error BatchAlreadySealed(bytes32 merkleRoot);
    error BatchNotFound(bytes32 merkleRoot);

    function sealBatch(
        bytes32 _merkleRoot,
        uint32 _leafCount,
        bytes32 _parentRoot
    ) external {
        if (_merkleRoot == bytes32(0)) revert ZeroRoot();
        if (_leafCount == 0) revert EmptyBatch();
        if (_batches[_merkleRoot].exists) revert BatchAlreadySealed(_merkleRoot);

        uint64 ts = uint64(block.timestamp);
        _batches[_merkleRoot] = BatchRecord({
            merkleRoot: _merkleRoot,
            leafCount: _leafCount,
            timestamp: ts,
            submitter: msg.sender,
            parentRoot: _parentRoot,
            exists: true
        });

        emit BatchSealed(_merkleRoot, _leafCount, msg.sender, _parentRoot, ts);
    }

    function getBatch(bytes32 _merkleRoot) external view returns (BatchRecord memory) {
        return _batches[_merkleRoot];
    }

    function verifyLeaf(
        bytes32 _merkleRoot,
        bytes32 _leaf,
        bytes32[] calldata _proof
    ) external view returns (bool) {
        if (!_batches[_merkleRoot].exists) revert BatchNotFound(_merkleRoot);
        if (_leaf == bytes32(0)) return false;

        bytes32 computed = _leaf;
        for (uint256 i = 0; i < _proof.length; i++) {
            bytes32 sibling = _proof[i];
            if (computed <= sibling) {
                computed = keccak256(abi.encodePacked(computed, sibling));
            } else {
                computed = keccak256(abi.encodePacked(sibling, computed));
            }
        }
        return computed == _merkleRoot;
    }
}
