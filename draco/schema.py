from pathlib import Path
from typing import Callable, Literal, TypeAlias, TypedDict

import narwhals as nw
import numpy as np
import pandas as pd
from narwhals.typing import IntoDataFrame

# Field types recognized by a Draco schema.
FieldType: TypeAlias = Literal["number", "string", "boolean", "datetime"]


class BaseFieldProps(TypedDict):
    """Properties shared by fields of all types in a `Schema`."""

    name: str
    type: FieldType
    unique: int
    entropy: float


class NumberFieldProps(BaseFieldProps):
    """Properties of a `number` field in a `Schema`."""

    min: int
    max: int
    std: int
    skew: int


class StringFieldProps(BaseFieldProps):
    """Properties of a `string` field in a `Schema`."""

    freq: int
    min_length: int
    max_length: int


class TemporalFieldProps(BaseFieldProps):
    """Properties of a `datetime` field in a `Schema`."""

    span_seconds: int


# Union of supported field properties.
FieldProps = NumberFieldProps | StringFieldProps | TemporalFieldProps | BaseFieldProps


class Schema(TypedDict):
    """Representation of a data schema including data and field properties."""

    number_rows: int
    field: list[FieldProps]


def dtype_to_field_type(ty: nw.dtypes.DType) -> FieldType:
    """Simple converter that translates Pandas column types to data types for Draco."""
    if ty.is_numeric():
        return "number"
    elif isinstance(ty, nw.dtypes.Boolean):
        return "boolean"
    elif isinstance(ty, nw.dtypes.String):
        return "string"
    elif ty.is_temporal():
        return "datetime"
    else:
        raise ValueError(f"unsupported type {ty}")


def schema_from_dataframe(
    df: IntoDataFrame,
    parse_data_type=dtype_to_field_type,
) -> Schema:
    """Read schema information from the given Pandas dataframe.

    :param df: DataFrame to generate schema for.
    :param parse_data_type: Function to parse data types.
    :return: A dictionary representing the schema.
    """
    nw_df = nw.from_native(df, eager_only=True)
    schema: Schema = {"number_rows": nw_df.shape[0], "field": []}

    for col in nw_df.columns:
        column = nw_df.get_column(col)
        props: FieldProps = _construct_field_props(column, parse_data_type)
        schema["field"].append(props)

    return schema


def _construct_field_props(
    column: nw.Series,
    parse_data_type: Callable[[nw.dtypes.DType], FieldType],
) -> FieldProps:
    """Construct a `FieldProps` object from a `DataFrame` column."""
    dtype = column.dtype
    data_type = parse_data_type(dtype)
    name = str(column.name)

    # Keep field names such as "count" and "proportion" out of the frequency table.
    counts = column.alias("value").value_counts().get_column("count").to_numpy()
    unique = len(counts)
    proportions = counts / counts.sum()
    entropy = -(proportions * np.log(proportions)).sum()
    entropy = round(entropy * 1000)

    if data_type == "number":
        skew = column.skew()
        # Skew is NaN for fields where each value is the same.
        field_is_constant = skew is None or np.isnan(skew)
        return NumberFieldProps(
            name=name,
            type=data_type,
            unique=unique,
            entropy=entropy,
            min=int(column.min()),
            max=int(column.max()),
            # For the purpose of reasoning, we treat standard deviation as 0 for constant fields indicating that there is zero variability.
            std=0 if field_is_constant else int(column.std()),
            # For the purpose of reasoning, we treat skew as 0 for constant fields indicating that the distribution is symmetric.
            skew=0 if field_is_constant else int(skew),
        )
    elif data_type == "string":
        return StringFieldProps(
            name=name,
            type=data_type,
            unique=unique,
            entropy=entropy,
            freq=int(counts.max()),
            min_length=int(column.str.len_chars().min()),
            max_length=int(column.str.len_chars().max()),
        )
    elif data_type == "datetime":
        return TemporalFieldProps(
            name=name,
            type=data_type,
            unique=unique,
            entropy=entropy,
            span_seconds=int((column.max() - column.min()).total_seconds()),
        )

    return BaseFieldProps(name=name, type=data_type, unique=unique, entropy=entropy)


def schema_from_file(file_path: Path, parse_data_type=dtype_to_field_type) -> Schema:
    """Read schema information from the given CSV or JSON file.

    :param file_path: Path to CSV or JSON file.
    :param parse_data_type: Function to parse data types.
    :raises ValueError: If the file has an unsupported data type.
    :return: A dictionary representing the schema.
    """
    if file_path.suffix == ".json":
        df = pd.read_json(str(file_path))
        return schema_from_dataframe(df, parse_data_type)
    elif file_path.suffix == ".csv":
        df = pd.read_csv(file_path)
        return schema_from_dataframe(df, parse_data_type)
    else:
        raise ValueError(f"unsupported file type {file_path}")
