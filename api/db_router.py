class WarehouseRouter:
    """Route warehouse app models to the warehouse DB, everything else to default."""

    app_labels = {"warehouse"}

    def db_for_read(self, model, **hints):
        if model._meta.app_label in self.app_labels:
            return "warehouse"
        return "default"

    def db_for_write(self, model, **hints):
        if model._meta.app_label in self.app_labels:
            return "warehouse"
        return "default"

    def allow_relation(self, obj1, obj2, **hints):
        return None

    def allow_migrate(self, db, app_label, model_name=None, **hints):
        if app_label in self.app_labels:
            return db == "warehouse"
        return db == "default"
