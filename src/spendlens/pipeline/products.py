"""Products: what each grocery item is, matched to packaged foods sold in India.

bronze.products       the landed Open Food Facts rows as received, every column as text
silver.products       one row per product: clean brand, category group and pack size
silver.item_matches   one row per grocery item name: its category and, if named, its brand
gold.category_spend   per household and month: grocery spend by category

An item is matched in one of three ways, kept in the match column:

  product    the item names a brand we know, and the rest of the name fits one product
  category   no brand, but products with nearly the same name agree on a category
  none       nothing is close enough; it is reported as "Not matched", never guessed

Names are compared word by word. The score is the share of words two names have in common
(0 to 1), so "Onion" fits "Onions" but not "American Cream & Onion Potato Chips".
"""

import logging

from pyspark.errors import AnalysisException
from pyspark.sql import Column, DataFrame, SparkSession, Window
from pyspark.sql import functions as F

logger = logging.getLogger(__name__)

MIN_SCORE = 0.6
NOT_MATCHED = "Not matched"
PRODUCE = "Fruit and vegetables"

# Open Food Facts tags -> our groups. The first group with a matching tag wins, so
# narrower groups come first: a milk drink is Dairy, not Drinks, and butter isn't a spread.
GROUPS = (
    ("Eggs", ("eggs", "chicken-eggs")),
    ("Oils and ghee", ("vegetable-oils", "ghee", "ghees", "clarified-butters")),
    ("Tea and coffee", ("teas", "coffees", "tea-bags", "instant-coffees")),
    ("Ice cream", ("ice-creams-and-sorbets", "ice-creams")),
    ("Supplements", ("dietary-supplements", "bodybuilding-supplements")),
    ("Bread", ("breads",)),
    ("Snacks and sweets", ("snacks", "confectioneries", "chocolates", "biscuits", "crisps")),
    ("Dairy", ("dairies", "milks", "paneer", "curd", "yogurts", "cheeses", "butters")),
    ("Oils and ghee", ("fats", "edible-oils", "oils")),
    ("Spices, sauces and spreads", ("condiments", "sauces", "spices", "spreads", "salts")),
    ("Drinks", ("beverages", "waters", "fruit-juices")),
    ("Noodles, pasta and cereal", ("noodles", "pastas", "breakfast-cereals")),
    ("Rice, atta and dal", ("rices", "flours", "wheats", "legumes", "pulses", "cereal-grains")),
    (PRODUCE, ("fruits", "vegetables", "fresh-foods", "dried-fruits")),
)
# Sold loose, so a database of packaged foods doesn't cover them well.
FRESH = ("onion", "potato", "tomato", "banana", "apple", "mango", "lemon", "ginger", "garlic")
STOPWORDS = ("a", "and", "of", "the", "with", "pack", "packet", "pc", "piece", "fresh")

NUMBER = r"(\d+(?:\.\d+)?)"
UNITS = r"(kgs?|gms?|grams?|g|ml|ltrs?|lit(?:re|er)s?|l|pcs?|pieces?)"
PACK = rf"{NUMBER}\s*{UNITS}\b"


def words(text: Column) -> Column:
    """The distinct words of a name, lower case, without pack size, filler or plurals."""
    plain = F.regexp_replace(F.lower(F.coalesce(text, F.lit(""))), PACK, " ")
    plain = F.regexp_replace(plain, r"['’]", "")
    plain = F.regexp_replace(plain, r"oes\b", "o")  # potatoes -> potato
    plain = F.regexp_replace(plain, r"(\w{3,}[^s\W])s\b", "$1")  # eggs -> egg, not glass
    found = F.split(F.trim(F.regexp_replace(plain, r"[^\p{L}\p{N}]+", " ")), " ")
    return F.array_distinct(
        F.filter(found, lambda w: (F.length(w) > 0) & ~w.isin(*STOPWORDS) & ~w.rlike(r"^\d+$"))
    )


def pack_size(text: Column) -> Column:
    """Pack size as (size, unit) in g, ml or pcs; nulls when the text has none."""
    lower = F.lower(F.coalesce(text, F.lit("")))
    number = F.regexp_extract(lower, PACK, 1).try_cast("decimal(12,3)")
    unit = F.regexp_extract(lower, PACK, 2)
    size = F.when(unit.rlike("^(kg|l)"), number * 1000).otherwise(number)
    kind = (
        F.when(unit.rlike("^(kg|g)"), "g").when(unit.rlike("^(l|ml)"), "ml").when(unit != "", "pcs")
    )
    return F.struct(size.cast("decimal(12,1)").alias("size"), kind.alias("unit"))


def read_products(spark: SparkSession, landing_dir: str) -> DataFrame | None:
    """Bronze: the landed product CSV, or None if none has been landed yet."""
    path = f"{landing_dir.rstrip('/')}/products/*.csv"
    try:
        df = spark.read.option("header", True).option("escape", '"').csv(path)
    except AnalysisException as error:
        if error.getCondition() != "PATH_NOT_FOUND":
            raise
        logger.info("no product files in %s, skipping product matching", path)
        return None
    return df.withColumn("_source_file", F.col("_metadata.file_name")).withColumn(
        "_loaded_at", F.current_timestamp()
    )


def clean_products(bronze: DataFrame) -> DataFrame:
    """Silver: named products, one per code, with brand, category group and pack size."""
    tags = F.split(F.coalesce("categories_tags", F.lit("")), ",")
    category = F.coalesce(
        *[
            F.when(F.arrays_overlap(tags, F.array(*[F.lit(f"en:{t}") for t in names])), group)
            for group, names in GROUPS
        ]
    )
    named = (
        bronze.filter(F.length(F.trim("product_name")) > 0)
        .dropDuplicates(["code"])
        .select(
            "code",
            F.trim("product_name").alias("product_name"),
            F.trim(F.split(F.coalesce("brands", F.lit("")), ",")[0]).alias("_brand"),
            category.alias("category"),
            pack_size("quantity").alias("_pack"),
            words(F.regexp_replace("categories_tags", "(^|,)[a-z]{2}:", " ")).alias("_kinds"),
        )
        .withColumn("_brand_key", F.array_join(words("_brand"), " "))
    )
    # "Britannia" and "britannia" are one brand: use its most common spelling.
    spelling = (
        named.filter("_brand_key != ''")
        .groupBy("_brand_key", "_brand")
        .count()
        .groupBy("_brand_key")
        .agg(F.max_by("_brand", F.struct("count", "_brand")).alias("brand"))
    )
    # Some rows have a kind of food as the brand, like "tea". It isn't a brand if more
    # products have that word in their categories than have it as their brand.
    kinds = (
        named.select("code", F.explode("_kinds").alias("_brand_key"))
        .groupBy("_brand_key")
        .agg(F.count("*").alias("_as_kind"))
    )
    ordinary = (
        named.groupBy("_brand_key")
        .agg(F.count("*").alias("_as_brand"))
        .join(kinds, "_brand_key")
        .filter("_as_kind > _as_brand")
        .select("_brand_key")
    )
    brands = spelling.join(ordinary, "_brand_key", "left_anti")
    return named.join(brands, "_brand_key", "left").select(
        "code",
        "product_name",
        "brand",
        "category",
        F.col("_pack.size").alias("pack_size"),
        F.col("_pack.unit").alias("pack_unit"),
    )


def match_items(names: DataFrame, products: DataFrame, min_score: float = MIN_SCORE) -> DataFrame:
    """Silver: the best match for each item_name in names."""
    items = names.select("item_name").distinct().withColumn("item_words", words("item_name"))
    catalogue = products.withColumn("brand_words", words("brand")).withColumn(
        "name_words", F.array_except(words("product_name"), "brand_words")
    )
    # Compare only products sharing at least one word with the item.
    pairs = (
        items.withColumn("word", F.explode("item_words"))
        .join(catalogue.withColumn("word", F.explode("name_words")), "word")
        .drop("word")
        .dropDuplicates(["item_name", "code"])
    )
    has_brand = (F.size("brand_words") > 0) & (
        F.size(F.array_except("brand_words", "item_words")) == 0
    )
    pairs = pairs.withColumn("has_brand", has_brand).withColumn(
        "rest",
        F.when(has_brand, F.array_except("item_words", "brand_words")).otherwise(
            F.col("item_words")
        ),
    )
    shared = F.size(F.array_intersect("rest", "name_words"))
    score = 2 * shared / (F.size("rest") + F.size("name_words"))
    close = pairs.withColumn("score", F.round(score, 3)).filter(F.col("score") >= min_score)

    pack = pack_size("item_name")
    best = Window.partitionBy("item_name").orderBy(
        F.col("score").desc(),
        F.coalesce(
            (F.col("pack_size") == pack["size"]) & (F.col("pack_unit") == pack["unit"]),
            F.lit(False),
        ).desc(),
        F.col("category").isNull(),
        "code",
    )
    by_product = (
        close.filter("has_brand")
        .withColumn("_rank", F.row_number().over(best))
        .filter("_rank = 1")
        .select("item_name", "code", "product_name", "brand", "category", "score")
    )
    # Without a brand, similar products vote; much closer names count for much more.
    by_category = (
        close.filter("category IS NOT NULL")
        .groupBy("item_name", "category")
        .agg(F.sum(F.pow("score", F.lit(8))).alias("votes"), F.max("score").alias("score"))
        .groupBy("item_name")
        .agg(F.max_by(F.struct("category", "score"), F.struct("votes", "category")).alias("vote"))
    )
    fresh = F.size(F.array_intersect("item_words", F.array(*map(F.lit, FRESH)))) == F.size(
        "item_words"
    )
    category = F.coalesce(F.col("p.category"), F.when(fresh, PRODUCE), F.col("vote.category"))
    return (
        items.join(by_product.alias("p"), "item_name", "left")
        .join(by_category, "item_name", "left")
        .select(
            "item_name",
            F.when(F.col("p.code").isNotNull(), "product")
            .when(category.isNotNull(), "category")
            .otherwise("none")
            .alias("match"),
            F.coalesce(category, F.lit(NOT_MATCHED)).alias("category"),
            F.col("p.brand").alias("brand"),
            F.col("p.code").alias("product_code"),
            F.col("p.product_name").alias("product_name"),
            F.coalesce(F.col("p.score"), F.when(fresh, 1.0), F.col("vote.score")).alias("score"),
            pack["size"].alias("pack_size"),
            pack["unit"].alias("pack_unit"),
        )
    )


def grocery_lines(orders: DataFrame, lines: DataFrame) -> DataFrame:
    """Lines from grocery apps and shops, with who bought them and when."""
    groceries = orders.filter(F.col("channel").isin("grocery_app", "store"))
    return lines.drop("order_date").join(groceries, "event_id")


def category_spend(orders: DataFrame, lines: DataFrame, matches: DataFrame) -> DataFrame:
    """Gold: grocery spend per household, month and category, before fees and discounts."""
    return (
        grocery_lines(orders, lines)
        .join(F.broadcast(matches.select("item_name", "category")), "item_name", "left")
        .groupBy(
            "user_id",
            F.date_format("order_date", "yyyy-MM").alias("month"),
            F.coalesce("category", F.lit(NOT_MATCHED)).alias("category"),
        )
        .agg(F.count("*").alias("items"), F.sum("line_total").alias("spent"))
    )
