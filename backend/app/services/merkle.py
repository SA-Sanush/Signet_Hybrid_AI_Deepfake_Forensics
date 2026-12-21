"""Sorted-pair keccak256 Merkle tree matching SignetMerkleBatch.sol."""

from eth_utils import keccak


def _to_bytes32(hex_str: str) -> bytes:
    cleaned = hex_str.removeprefix("0x").lower()
    raw = bytes.fromhex(cleaned)
    if len(raw) != 32:
        raise ValueError(f"Expected 32-byte hex hash, got {len(raw)} bytes")
    return raw


def hash_pair(a: bytes, b: bytes) -> bytes:
    """Sorted-pair keccak256 matching OpenZeppelin / SignetMerkleBatch.sol."""
    return keccak(a + b) if a <= b else keccak(b + a)


def build_merkle_tree(leaf_hexes: list[str]) -> tuple[str, dict[str, list[str]]]:
    """Build a sorted-pair keccak256 Merkle tree and return (root_hex, {leaf_hex: proof_list})."""
    if not leaf_hexes:
        raise ValueError("Cannot build Merkle tree from empty leaf list.")

    raw_leaves = [_to_bytes32(h) for h in leaf_hexes]
    proofs: dict[int, list[bytes]] = {i: [] for i in range(len(raw_leaves))}
    level = list(raw_leaves)
    # Track which original leaf indices belong to each node at the current level
    index_groups = [[i] for i in range(len(raw_leaves))]

    while len(level) > 1:
        next_level: list[bytes] = []
        next_groups: list[list[int]] = []
        for i in range(0, len(level), 2):
            left = level[i]
            left_group = index_groups[i]
            if i + 1 < len(level):
                right = level[i + 1]
                right_group = index_groups[i + 1]
                for idx in left_group:
                    proofs[idx].append(right)
                for idx in right_group:
                    proofs[idx].append(left)
                next_level.append(hash_pair(left, right))
                next_groups.append(left_group + right_group)
            else:
                # Odd leaf promoted unchanged
                next_level.append(left)
                next_groups.append(left_group)
        level = next_level
        index_groups = next_groups

    root_hex = "0x" + level[0].hex()
    proof_map = {
        "0x" + raw_leaves[i].hex(): ["0x" + p.hex() for p in proofs[i]]
        for i in range(len(raw_leaves))
    }
    return root_hex, proof_map


def verify_merkle_proof(root_hex: str, leaf_hex: str, proof_hexes: list[str]) -> bool:
    computed = _to_bytes32(leaf_hex)
    for step in proof_hexes:
        computed = hash_pair(computed, _to_bytes32(step))
    return computed == _to_bytes32(root_hex)
