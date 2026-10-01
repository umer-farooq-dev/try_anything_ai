from django.db import migrations

# Products imported before P3-T10 get the search_vector the services now maintain (same SQL, all rows).
FILL = """
UPDATE catalog_product p SET search_vector =
    setweight(to_tsvector('simple', p.title), 'A') || setweight(to_tsvector('simple', b.name), 'B')
    || setweight(to_tsvector('simple', c.name), 'C') || setweight(to_tsvector('simple', p.description), 'D')
FROM catalog_brand b, catalog_category c
WHERE b.id = p.brand_id AND c.id = p.category_id
"""


class Migration(migrations.Migration):
    dependencies = [("catalog", "0003_media_class_override")]

    operations = [migrations.RunSQL(FILL, migrations.RunSQL.noop)]
