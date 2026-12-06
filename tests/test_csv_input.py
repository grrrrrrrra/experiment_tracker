import pytest

from tracker.csv_input import read_points


def test_wide():
    assert read_points(b"step;mae;loss\n0;0,4;\n2;0,2;1") == [
        ("mae", 0, 0.4),
        ("mae", 2, 0.2),
        ("loss", 2, 1.0),
    ]


def test_long():
    assert read_points(b"run_id,key,step,value,ts\na,f1,7,0.8,0") == [("f1", 7, 0.8)]


@pytest.mark.parametrize(
    "data",
    [
        "step,x\n1,nan",
        "step,x\n1,2\n1,3",
        "x\n2",
        "step,x\n",
        "run_id,key,step,value\na,x,0,1\nb,x,1,2",
    ],
)
def test_invalid(data):
    with pytest.raises(ValueError, match=r".+"):
        read_points(data.encode())
