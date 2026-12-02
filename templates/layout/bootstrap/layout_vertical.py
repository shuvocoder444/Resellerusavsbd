import json

from django.conf import settings

from web_project.template_helpers.theme import TemplateHelper

menu_file_path =  settings.BASE_DIR / "templates" / "layout" / "partials" / "menu" / "vertical" / "json" / "vertical_menu.json"

"""
This is an entry and Bootstrap class for the theme level.
The init() function will be called in web_project/__init__.py
"""


class TemplateBootstrapLayoutVertical:
    def init(context):
        context.update(
            {
                "layout": "vertical",
                "content_navbar": True,
                "is_navbar": True,
                "is_footer": True,
                "is_menu": True,
                "navbar_detached": True,
            }
        )

        # map_context according to updated context values
        TemplateHelper.map_context(context)

        TemplateBootstrapLayoutVertical.init_menu_data(context)

        return context

    def init_menu_data(context):
        requested_menu = context.get("menu_file")
        fallback_path = menu_file_path

        # Use the role-specific menu path from the view context when provided.
        if requested_menu:
            menu_filename = requested_menu.split("/")[-1]
            resolved_menu_path = settings.BASE_DIR / "templates" / "layout" / "partials" / "menu" / "vertical" / "json" / menu_filename
        else:
            resolved_menu_path = fallback_path

        menu_data = json.load(resolved_menu_path.open()) if resolved_menu_path.exists() else {"menu": []}

        if isinstance(menu_data, list):
            menu_data = {"menu": menu_data}

        # Updated context with menu_data
        context.update({"menu_data": menu_data})
