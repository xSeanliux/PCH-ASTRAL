from enum import StrEnum, auto


class InferenceMethod(StrEnum):
    """Base of every inference method. Memberless, so it can be subclassed."""


class TreeInferenceMethod(InferenceMethod):
    PCH_ASTRAL3 = "pch_astral3"
    PCH_WASTRAL = "pch_wastral"
    PCH_W_TREE_QMC = "pch_w_tree_qmc"
    MP = "mp"
    GA = "ga"
    # A tree of blobs: input to network methods (BROOQS, NetCS), not a species tree.
    TOB_QMC = "tob_qmc"


class NetworkInferenceMethod(InferenceMethod):
    CAMUS = "camus"
    CAMUS_BIDIRECTIONAL = "camus_bidirectional"
    CATNIP = "catnip"
    SNAQ = "snaq"
    BROOQS = "brooqs"
    NETCS = "netcs"


class RunStatus(StrEnum):
    OK = "ok"  # the command exited 0
    FAILED = "failed"  # non-zero exit
    TIMEOUT = "timeout"  # killed past its time limit (network scoring only)


class ConsensusMethod(StrEnum):
    PASSTHROUGH = auto()  # R calls this "average" (-m 1) but it returns all trees as-is
    MAJORITY = auto()
    MAP = auto()
    MCC = auto()
