from django.db import migrations, models

class Migration(migrations.Migration):
    dependencies = [("lms", "0001_initial")]
    operations = [migrations.AddField(model_name="recording", name="manual", field=models.BooleanField(default=False))]
