# Experimental BN254 reciprocal range proof adaptation

Derived from distributed-lab/bp-pp commit aadc96c656778180d114a7ee4e35620ff002affa (MIT).
The original README is retained as UPSTREAM_README.md, not an API guide to this port.

Changes: arkworks BN254 groups and scalar field; 64-byte reduced transcript challenges;
pre-challenge commitments to both digit and multiplicity vectors, bound as second and
third arithmetic-circuit inputs; canonical compressed fixed-shape proof encoding in
parent native/src/bp.rs; deterministic domain-separated point generation with unknown
pairwise discrete logs; transaction context and bases bound into the transcript.

This is a research performance prototype of a BP++ reciprocal/WNLA construction,
not the original authors' optimized artifact or an independently audited library.
The caller supplies existing value/blinding bases. Two u64 proofs are used separately.
No claimed proof aggregation or constant-time implementation.
