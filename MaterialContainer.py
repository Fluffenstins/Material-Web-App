import json
import os

from MaterialCore import Material, Site, CataloguedItem, MaterialAllocation
from STCore import TimeEntry, Project
from AppCore import Action, User, Role, Comment, File, ITEM_SPACE
from copy import deepcopy
import threading
from datetime import datetime, date, time
import zipfile


class CoreMaterialManager:
    def __init__(self):
        self.save_loc = "SaveData"
        self.sites = {}
        self.material = {}
        self.users = {}
        self.items = {}
        self.roles = {}
        self.comments = {}
        self.files = {}
        self.time_entries = {}
        self.projects = {}
        self.material_allocations = {}
        self.action_history = []
        self.last_action_date = datetime.now()

        self.item_type_options = [
            {'id': '01', 'text': 'Misc'},
            {'id': '02', 'text': 'Consumables'},
            {'id': '03', 'text': 'Duct'},
            {'id': '04', 'text': 'Vaults'},
            {'id': '05', 'text': 'Endcaps'},
            {'id': '06', 'text': 'Connectors'},
            {'id': '07', 'text': 'Buried Microcable'},
            {'id': '08', 'text': 'Aerial Microcable'},
            {'id': '09', 'text': 'Drop Cable'},
            {'id': '10', 'text': 'Splicing Tray'},
            {'id': '11', 'text': 'Splitters'},
            {'id': '12', 'text': 'Tie wraps'},
            {'id': '13', 'text': 'Tape'},
            {'id': '14', 'text': 'OLT'}
        ]

        self.supplier_options = [
            {'id': 'HA', 'text': 'Hall'},
            {'id': 'HX', 'text': 'Hexatronic'},
            {'id': 'NR', 'text': 'Noramco'},
            {'id': 'TW', 'text': 'TVC/Wesco'},
            {'id': 'NK', 'text': 'Nokia'},
            {'id': 'CN', 'text': 'Connect'},
            {'id': 'TC', 'text': 'Technity'},
            {'id': 'MC', 'text': 'CT&M'},
            {'id': 'TX', 'text': 'Telonix'}
        ]

        self.save_after_action = True

    def make_backup(self):
        save_path = "savedata_backup.zip"
        files_to_zip = os.listdir("SaveData")
        paths_to_zip = [f"SaveData/{i}" for i in files_to_zip if i[-5:].lower() == '.json']
        print(paths_to_zip)
        with zipfile.ZipFile(save_path, "w", compression=zipfile.ZIP_DEFLATED) as zipf:
            for file in paths_to_zip:
                zipf.write(file, arcname=os.path.basename(file))
        print(save_path)
        return save_path

    def save_json(self):
        self._save_core_dict_json(self.sites, "sites")
        self._save_core_dict_json(self.material, "material")
        self._save_core_dict_json(self.users, "users")
        self._save_core_dict_json(self.items, "items")
        self._save_core_dict_json(self.roles, "roles")
        self._save_core_dict_json(self.comments, "comments")
        self._save_core_dict_json(self.files, "files")
        self._save_core_dict_json(self.time_entries, "time_entries")
        self._save_core_dict_json(self.projects, "projects")
        self._save_core_dict_json(self.material_allocations, "material_allocations")

        self._save_core_list_json(self.action_history, "action_history")

    def load_json(self):
        self.sites = self._load_core_dict_json('sites', Site)
        self.material = self._load_core_dict_json('material', Material)
        self.users = self._load_core_dict_json('users', User)
        self.items = self._load_core_dict_json('items', CataloguedItem)
        self.roles = self._load_core_dict_json('roles', Role)
        self.comments = self._load_core_dict_json('comments', Comment)
        self.files = self._load_core_dict_json('files', File)
        self.time_entries = self._load_core_dict_json('time_entries', TimeEntry)
        self.projects = self._load_core_dict_json('projects', Project)
        self.material_allocations = self._load_core_dict_json('material_allocations', MaterialAllocation)

        self.action_history = self._load_core_list_json('action_history', Action)

    def async_save(self):
        save_thread = threading.Thread(target=self.save_json)
        save_thread.start()

    def lookup(self, item_id):
        item_obj = ITEM_SPACE[item_id]
        return item_obj

    def generate_item_id(self, item_type, supplier):
        item_type_code = '01'
        for item_type_option in self.item_type_options:
            if item_type_option['text'] == item_type:
                item_type_code = item_type_option['id']
                break
        supplier_code = 'QQ'
        for supplier_option in self.supplier_options:
            if supplier_option['text'] == supplier:
                supplier_code = supplier_option['id']
                break

        item_pointer = 1

        def create_item_id():
            return f"{item_type_code}{supplier_code}{item_pointer:04d}"

        while self.find_item(create_item_id()) is not None:
            item_pointer += 1

        new_item_id = create_item_id()
        return new_item_id

    def _format_iso_date(self, date_obj):
        date_str = date_obj.strftime("%Y-%m-%dT%H:%M")
        return date_str

    def _save_core_dict_json(self, core_dict, save_name):
        save_data = {obj_id: obj.json() for obj_id, obj in core_dict.items()}
        with open(f"{self.save_loc}/{save_name}.json", 'w') as file:
            json.dump(save_data, file)

    def _save_core_list_json(self, core_list, save_name):
        save_data = [obj.json() for obj in core_list]
        with open(f"{self.save_loc}/{save_name}.json", 'w') as file:
            json.dump(save_data, file)

    def _load_core_dict_json(self, save_name, core_class):
        try:
            with open(f"{self.save_loc}/{save_name}.json") as file:
                raw_data = json.load(file)
        except FileNotFoundError:
            raw_data = {}
        ret = {key: core_class(save_data=data) for key, data in raw_data.items()}
        return ret

    def _load_core_list_json(self, save_name, core_class):
        try:
            with open(f"{self.save_loc}/{save_name}.json") as file:
                raw_data = json.load(file)
        except FileNotFoundError:
            raw_data = []
        ret = [core_class(save_data=data) for data in raw_data]
        return ret

    def ensure_material(self, site, item_id, user_id=None):
        item_id = item_id.strip()
        material_obj = site.find_material(item_id, allow_unique=False)
        if material_obj is not None:
            return material_obj
        material_obj = self.create_material(site, item_id, user_id=user_id)
        return material_obj

    def ensure_site(self, site_type, site_id, address=None, user_id=None):
        try:
            site_obj = self.lookup(site_id)
            return site_obj
        except KeyError:
            pass
        for obj_id, site in self.sites.items():
            site_obj = site.find_site(site_id)
            if site_obj is not None:
                return site_obj

        site = self.create_site(site_type=site_type, site_id=site_id, address=address, user_id=user_id)
        return site

    def ensure_item(self, item_id, user_id=None):
        item_id = item_id.strip()
        item = self.find_item(item_id)
        if item is not None:
            return item

        item = self.create_item(item_id=item_id, user=user_id)
        return item

    def find_site(self, site_id):
        if not site_id:
            return None
        try:
            obj = self.lookup(site_id)
            if type(obj) is Site:
                return obj
        except KeyError:
            pass
        if not site_id:
            return None
        for obj_id, site in self.sites.items():
            ret = site.find_site(site_id)
            if ret is not None:
                return ret

    def find_project(self, project_id):
        if project_id is None:
            return None
        try:
            obj = self.lookup(project_id)
            if type(obj) is Project:
                return obj
        except KeyError:
            pass
        def simplify_str(text):
            text = text.lower()
            for i in ' \t\n\xa0':
                text = text.replace(i, '')
            return text

        simple_project_id = simplify_str(project_id)

        if not project_id:
            return None
        for obj_id, project in self.projects.items():
            for possible_match in (project.customer_id, project.nb_id, project.st_id):
                if possible_match is None:
                    continue
                if simple_project_id == simplify_str(possible_match):
                    return project

    def find_material(self, site, item_id):
        if not item_id:
            return None
        item_id = item_id.strip()
        material_obj = site.find_material(item_id)
        return material_obj

    def find_item(self, item_id):
        if not item_id:
            return None
        try:
            item_obj = self.lookup(item_id)
            return item_obj
        except KeyError:
            pass
        item_id = item_id.strip().lower()
        for obj_id, item in self.items.items():
            if item_id == item.item_id.strip().lower() or (item.nubuild_id is not None and item_id == item.nubuild_id.lower()):
                return item.get_item()

    def find_user(self, user_str):
        if user_str is None:
            return None
        try:
            return self.users[user_str]
        except KeyError:
            pass
        try:
            obj = self.lookup(user_str)
            if isinstance(obj, User):
                return obj
            return None
        except KeyError:
            pass
        user_str = user_str.replace(" - Training", "")

        def simplify_str(text):
            text = text.lower()
            for i, j in [['ñ', 'n']]:
                text = text.replace(i, j)
            return text

        user_str = simplify_str(user_str)
        for obj_id, user in self.users.items():
            if simplify_str(user.email) == user_str:
                return user
            if simplify_str(user.display_name) == user_str:
                return user
        return None

    def find_role(self, role_id):
        if role_id is None:
            return None
        try:
            return self.roles[role_id]
        except KeyError:
            pass

        for obj_id, role in self.roles.items():
            if role.display_name == role_id:
                return role
        return None

    def check_permission(self, user_id, permission_ids: list):
        user_obj = self.find_user(user_id)
        for permission_id in permission_ids:
            if not user_obj.check_permission(permission_id):
                continue
            return True
        return False

    def create_site(self, site_id, site_type, status=None, parent_site_ids=(), user_id=None, address=None, shorthand=None):
        action = Action(
            'create_site',
            site_type=site_type,
            parent_site_ids=parent_site_ids,
            site_id=site_id,
            user=user_id,
            status=status,
            address=address,
            shorthand=shorthand
        )
        site = self.enact_action(action)
        return site

    def create_material(self, site, item_id, user_id=None):

        action = Action('create_material', site=site.id, item_id=item_id, user=user_id)
        material_obj = self.enact_action(action)
        return material_obj

    def create_role(self, name, user_id=None):
        action = Action('create_role', name=name, user=user_id)
        role_obj = self.enact_action(action)
        return role_obj

    def create_file(self, parent_id, file_name, extension, extension_type, source, file_type=None, user_id=None):
        action = Action(
            'create_file',
            parent_id=parent_id,
            file_name=file_name,
            extension=extension,
            extension_type=extension_type,
            source=source,
            file_type=None,
            user=user_id
        )
        file_obj = self.enact_action(action)
        return file_obj

    def create_project(self, status, customer_id, nb_id, st_id, location=None, user_id=None):
        action = Action(
            'create_project',
            status=status,
            customer_id=customer_id,
            nb_id=nb_id,
            st_id=st_id,
            location=location,
            user=user_id
        )
        project_obj = self.enact_action(action)
        return project_obj

    def create_material_allocation(self, parent_material_id, target_site_id, qty=None, user_id=None):
        action = Action(
            'create_material_allocation',
            parent_material_id=parent_material_id,
            target_site_id=target_site_id,
            qty=qty,
            user=user_id
        )
        material_allocation_obj = self.enact_action(action)
        return material_allocation_obj

    def create_time_entry(self, project, status=None, target=None, work_start=None, work_end=None, notes=None, user_id=None):
        action = Action(
            'create_time_entry',
            project=project,
            status=status,
            target=target,
            work_start=work_start,
            work_end=work_end,
            notes=notes,
            user=user_id
        )
        project_obj = self.enact_action(action)
        return project_obj

    def fulfill_material_allocation(self, material_allocation_id, qty, user_id=None):
        action = Action(
            'fulfill_material_allocation',
            material_allocation_id=material_allocation_id,
            qty=qty,
            user=user_id
        )
        ret = self.enact_action(action)
        return ret

    def add_user_role(self, target_user_id, role_id, user_id=None):
        action = Action('add_user_role', target_user_id=target_user_id, role_id=role_id, user=user_id)
        role_obj = self.enact_action(action)
        return role_obj

    def remove_user_role(self, target_user_id, role_id, user_id=None):
        action = Action('remove_user_role', target_user_id=target_user_id, role_id=role_id, user=user_id)
        role_obj = self.enact_action(action)
        return role_obj

    def add_role_permission(self, role_id, permission, user_id=None):
        action = Action('add_role_permission', role_id=role_id, permission=permission, user=user_id)
        role_obj = self.enact_action(action)
        return role_obj

    def remove_role_permission(self, role_id, permission, user_id=None):
        action = Action('remove_role_permission', role_id=role_id, permission=permission, user=user_id)
        role_obj = self.enact_action(action)
        return role_obj

    def create_item(self, item_id, mpn=None, description=None, user=None, shorthand=None, item_type=None, supplier=None, tracked=False):
        action = Action(
            'create_item',
            item_id=item_id,
            mpn=mpn,
            description=description,
            shorthand=shorthand,
            user=user,
            item_type=item_type,
            supplier=supplier,
            tracked=tracked
        )
        item = self.enact_action(action)
        return item

    def create_user(self, email, password, first_name, last_name):
        # if the provided password is not already encrypted, Grady, I will lose it on you.
        action = Action('create_user', email=email, password=password, first_name=first_name, last_name=last_name)
        user = self.enact_action(action)
        return user

    def receive(self, user_id, project_id, item_id, qty, location, unique_id=None, date_str=None):
        action = Action(
            action_type='receive',
            user=user_id,
            project_id=project_id,
            item_id=item_id,
            qty=qty,
            location=location,
            date_str=date_str,
            unique_id=unique_id
        )
        action.description = "Receive material."
        ret = self.enact_action(action)
        return ret

    def move_out(self, user_id, project_id, item_id, qty, location, date_str=None):
        action = Action(
            action_type='move_out',
            user=user_id,
            project_id=project_id,
            item_id=item_id,
            qty=qty,
            location=location,
            date_str=date_str
        )
        action.description = f"Move out material from {location} to {project_id}."
        ret = self.enact_action(action)
        return ret

    def transfer_material(self, user_id, source_id, target_id, item_id, qty, date_str=None):
        action = Action(
            action_type='transfer_material',
            user=user_id,
            source_id=source_id,
            target_id=target_id,
            item_id=item_id,
            qty=qty,
            date_str=date_str
        )
        action.description = f"Transfer material from {source_id} to {target_id}."
        ret = self.enact_action(action)
        return ret

    def transfer_all_material(self, user_id, source_id, target_id):
        action = Action(
            action_type='transfer_all_material',
            user=user_id,
            source_id=source_id,
            target_id=target_id
        )
        action.description = f"Transfer all material from {source_id} to {target_id}."
        ret = self.enact_action(action)
        return ret

    def set_inventory(self, user_id, site_id, item_id, qty: int, mat_id=None):
        action = Action(
            action_type='set_inventory',
            user=user_id,
            site_id=site_id,
            item_id=item_id,
            mat_id=mat_id,
            qty=qty
        )
        ret = self.enact_action(action)
        return ret

    def set_site_parent(self, user_id, site_id, parent_site_id):
        action = Action(
            action_type='set_site_parent',
            user=user_id,
            site_id=site_id,
            parent_site_id=parent_site_id
        )
        action.description = "Parent site set."
        ret = self.enact_action(action)
        return ret

    def set_material_parent(self, user_id, material_id, parent_site_id):
        action = Action(
            action_type='set_material_parent',
            user=user_id,
            material_id=material_id,
            parent_site_id=parent_site_id
        )
        action.description = "Parent site set."
        ret = self.enact_action(action)
        return ret

    def remove_site_parent(self, user_id, site_id, parent_site_id):
        action = Action(
            action_type='remove_site_parent',
            user=user_id,
            site_id=site_id,
            parent_site_id=parent_site_id
        )
        action.description = "Parent site removed."
        self.enact_action(action)

    def patch_site(self, user_id, site_id, data):
        action = Action(
            action_type='patch_site',
            user=user_id,
            site_id=site_id,
            data=data
        )
        action.description = "Site settings changed."
        ret = self.enact_action(action)
        return ret

    def patch_item(self, user_id, item_id, data):
        action = Action(
            action_type='patch_item',
            user=user_id,
            item_id=item_id,
            data=data
        )
        action.description = "Item settings changed."
        ret = self.enact_action(action)
        return ret

    def patch_time_entry(self, user_id, time_entry_id, data):
        action = Action(
            action_type='patch_time_entry',
            user=user_id,
            time_entry_id=time_entry_id,
            data=data
        )
        action.description = "Time entry settings changed."
        ret = self.enact_action(action)
        return ret

    def patch_generic_obj(self, user_id, obj_id, data):
        action = Action(
            action_type='patch_object',
            user=user_id,
            obj_id=obj_id,
            data=data
        )
        action.description = "Object data changed."
        ret = self.enact_action(action)
        return ret
    
    def dispense_material(self, user_id, source, recipient, project, material, qty):
        action = Action(
            action_type='dispense_material',
            user=user_id, 
            source=source, 
            recipient=recipient, 
            project=project, 
            material=material, 
            qty=qty
        )
        action.description = "Material dispensed to field."
        ret = self.enact_action(action)
        return ret

    def deprecate_item(self, user_id, item_id, correct_item_id):
        action = Action(
            action_type='deprecate_item',
            user=user_id,
            item_id=item_id,
            correct_item_id=correct_item_id
        )
        action.description = f"Correcting item {item_id} to {correct_item_id}"
        self.enact_action(action)
        return action

    def create_comment(self, user_id, parent_id, text):
        action = Action(
            action_type='create_comment',
            user=user_id,
            parent_id=parent_id,
            text=text
        )
        action.description = f"Comment made."
        self.enact_action(action)
        return action

    def enact_action(self, action):
        # people are adding spaces by accident, this removes them before updating the system
        action.strip_data()
        action_dict = {
            'receive': self._receive,
            'create_material': self._create_material,
            'create_site': self._create_site,
            'move_out': self._move_out,
            'create_item': self._create_item,
            'create_user': self._create_user,
            'set_site_parent': self._set_site_parent,
            'set_material_parent': self._set_material_parent,
            'transfer_material': self._transfer_material,
            'set_inventory': self._set_inventory,
            'transfer_all_material': self._transfer_all_material,
            'patch_site': self._patch_site,
            'deprecate_item': self._deprecate_item,
            'patch_item': self._patch_item,
            'patch_time_entry': self._patch_time_entry,
            'remove_site_parent': self._remove_site_parent,
            'create_role': self._create_role,
            'add_role_permission': self._add_role_permission,
            'remove_role_permission': self._remove_role_permission,
            'add_user_role': self._add_user_role,
            'remove_user_role': self._remove_user_role,
            'create_comment': self._create_comment,
            'create_file': self._create_file,
            'create_project': self._create_project,
            'create_time_entry': self._create_time_entry,
            'create_material_allocation': self._create_material_allocation,
            'fulfill_material_allocation': self._fulfill_material_allocation,
            'patch_object': self._patch_generic_obj,
            'dispense_material': self._dispense_material
        }
        ret = None
        try:
            ret = action_dict[action.action_type](action)
            action.processed = True
            try:
                action.user = action.output['user_id']
            except KeyError:
                pass
            # note that the action is not added to history unless it fully goes through
            self.action_history.append(action)
            self.last_action_date = datetime.now()
            if self.save_after_action:
                self.async_save()
        except Exception as e:
            raise e
        return ret

    def _create_material(self, action):

        site_id = action.data['site']
        item_id = action.data['item_id']
        user_id = action.data['user']

        user_obj = self.find_user(user_id)

        site = self.sites[site_id]

        item_obj = self.ensure_item(item_id)

        material_obj = Material(item_id=item_obj.id, name=item_id)
        material_obj.parent_site = site.id
        self.material[material_obj.id] = material_obj

        site.material_children.append(material_obj.id)

        site.add_action(action)
        material_obj.add_action(action)
        item_obj.add_action(action)

        action.add_output('site_id', site.id)
        action.add_output('material_id', material_obj.id)
        action.add_output('catalogue_item_id', item_obj.id)
        if user_obj is not None:
            action.add_output('user_id', user_obj.id)

        return material_obj

    def _create_role(self, action):

        name = action.data['name']
        user_id = action.data['user']

        user_obj = self.find_user(user_id)

        role_obj = Role(name=name)

        self.roles[role_obj.id] = role_obj

        role_obj.add_action(action)
        user_obj.add_action(action)

        action.add_output('role_id', role_obj.id)
        action.add_output('user_id', user_obj.id)

        return role_obj

    def _create_comment(self, action):

        parent_id = action.data['parent_id']
        text = action.data['text']
        user_id = action.data['user']

        user_obj = self.find_user(user_id)
        parent_obj = self.lookup(parent_id)

        if user_obj is None:
            raise KeyError(f"Unable to find user object: {user_id}")

        if parent_obj is None:
            raise KeyError(f"Unable to find parent object: {parent_id}")

        if text is None:
            raise KeyError(f"No text provided")

        comment_obj = Comment(
            parent_id=parent_obj.id,
            user_id=user_id,
            text=text
        )

        parent_obj.comments.append(comment_obj.id)

        self.comments[comment_obj.id] = comment_obj

        comment_obj.add_action(action)
        user_obj.add_action(action)
        parent_obj.add_action(action)

        action.add_output('parent_id', parent_obj.id)
        action.add_output('comment_id', comment_obj.id)

        return comment_obj

    def _add_user_role(self, action):
        role_id = action.data['role_id']
        target_user_id = action.data['target_user_id']
        user_id = action.data['user']

        role_obj = self.find_role(role_id)
        target_user_obj = self.find_user(target_user_id)
        user_obj = self.find_user(user_id)

        if role_obj is None:
            raise KeyError(f"role {role_id} not found to add to {target_user_id}")

        target_user_obj.add_role(role_id)

        role_obj.add_action(action)
        target_user_obj.add_action(action)
        if user_obj is not None and user_obj.id != target_user_obj.id:
            user_obj.add_action(action)

        action.add_output('target_user_id', target_user_obj.id)
        action.add_output('role_id', role_obj.id)
        if user_obj is not None:
            action.add_output('user_id', user_obj.id)

        return target_user_obj

    def _remove_user_role(self, action):
        role_id = action.data['role_id']
        target_user_id = action.data['target_user_id']
        user_id = action.data['user']

        role_obj = self.find_role(role_id)
        target_user_obj = self.find_user(target_user_id)
        user_obj = self.find_user(user_id)

        if role_obj is None:
            raise KeyError(f"role {role_id} not found to remove from {target_user_id}")

        target_user_obj.remove_role(role_id)

        role_obj.add_action(action)
        target_user_obj.add_action(action)
        if user_obj.id != target_user_obj.id:
            user_obj.add_action(action)

        action.add_output('target_user_id', target_user_obj.id)
        action.add_output('role_id', role_obj.id)
        action.add_output('user_id', user_obj.id)

        return target_user_obj

    def _add_role_permission(self, action):
        role_id = action.data['role_id']
        permission = action.data['permission']
        user_id = action.data['user']

        user_obj = self.find_user(user_id)
        role_obj = self.find_role(role_id)

        if role_obj is None:
            return
        if user_obj is None:
            return

        role_obj.add_permission(permission)

        role_obj.add_action(action)
        user_obj.add_action(action)

        action.add_output('role_id', role_obj.id)
        action.add_output('user_id', user_obj.id)

        return role_obj

    def _remove_role_permission(self, action):
        role_id = action.data['role_id']
        permission = action.data['permission']
        user_id = action.data['user']

        user_obj = self.find_user(user_id)
        role_obj = self.find_role(role_id)

        if role_obj is None:
            return
        if user_obj is None:
            return

        role_obj.remove_permission(permission)

        role_obj.add_action(action)
        user_obj.add_action(action)

        action.add_output('role_id', role_obj.id)
        action.add_output('user_id', user_obj.id)

        return role_obj

    def _create_item(self, action):

        item_id = action.data['item_id']
        mpn = action.data['mpn']
        description = action.data['description']
        shorthand = action.data['shorthand']
        item_type = action.data['item_type']
        supplier = action.data['supplier']
        tracked = action.data['tracked']
        user_id = action.data['user']

        if item_type is not None and supplier is not None:
            nubuild_id = self.generate_item_id(item_type=item_type, supplier=supplier)
        else:
            nubuild_id = None

        user_obj = self.find_user(user_id)

        item_obj = CataloguedItem(
            item_id=item_id,
            mpn=mpn,
            nubuild_id=nubuild_id,
            description=description,
            shorthand=shorthand,
            tracked=tracked
        )

        self.items[item_obj.id] = item_obj

        item_obj.add_action(action)
        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('catalogued_item_id', item_obj.id)

        return item_obj

    def _create_site(self, action):

        try:
            parent_site_ids = action.data['parent_site_ids']
        except KeyError:
            parent_site_ids = []
        site_type = action.data['site_type']
        status = action.data['status']
        site_id = action.data['site_id'].strip()
        user_id = action.data['user']
        address = action.data['address']
        shorthand = action.data['shorthand']

        user_obj = self.find_user(user_id)

        # Create the site
        site_obj = Site(site_type=site_type, site_id=site_id, name=site_id, status=status, address=address, shorthand=shorthand)
        self.sites[site_obj.id] = site_obj

        for parent_site_id in parent_site_ids:
            try:
                parent_site = self.sites[parent_site_id]
            except KeyError:
                continue
            site_obj.attach_site_parent(parent_site)

        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        site_obj.add_action(action)
        action.add_output('site_id', site_obj.id)

        return site_obj

    def _create_user(self, action):
        email = action.data['email']
        first_name = action.data['first_name']
        last_name = action.data['last_name']
        password = action.data['password']

        existing_user = self.find_user(email)
        if existing_user is not None:
            print("email already exists")
            raise KeyError("Email already exists. Please provide a new email, reset password, or login using previous credentials.")

        new_user = User(
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name
        )

        self.users[new_user.id] = new_user

        new_user.add_action(action)

        action.add_output('user_id', new_user.id)

        # make sure that they start with some minimum permissions
        self.add_user_role(
            target_user_id=new_user.id,
            role_id=self.find_role('Default').id
        )

        return new_user

    def _create_file(self, action):
        parent_id = action.data['parent_id']
        file_name = action.data['file_name']
        extension = action.data['extension']
        extension_type = action.data['extension_type']
        source = action.data['source']
        file_type = action.data['file_type']
        user_id = action.data['user']

        user_obj = self.find_user(user_id)

        # safety checks
        try:
            parent_obj = self.lookup(parent_id)
        except KeyError:
            raise KeyError("No parent found for file upload.")

        file_obj = File(
            parent=parent_obj.id,
            file_name=file_name,
            extension=extension,
            extension_type=extension_type,
            file_type=file_type,
            source=source
        )

        self.files[file_obj.id] = file_obj

        parent_obj.add_file(file_obj)

        file_obj.add_action(action)
        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('file_id', file_obj.id)

        return file_obj

    def _create_project(self, action):
        status = action.data['status']
        customer_id = action.data['customer_id']
        nb_id = action.data['nb_id']
        st_id = action.data['st_id']
        location = action.data['location']
        user_id = action.data['user']

        user_obj = self.find_user(user_id)

        project_obj = Project(
            status=status,
            customer_id=customer_id,
            nb_id=nb_id,
            st_id=st_id,
            location=location
        )

        self.projects[project_obj.id] = project_obj

        project_obj.add_action(action)
        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('project_id', project_obj.id)

        return project_obj

    def _create_material_allocation(self, action):
        parent_material_id = action.data['parent_material_id']
        target_site_id = action.data['target_site_id']
        qty = int(action.data['qty'])
        user_id = action.data['user']

        user_obj = self.find_user(user_id)
        target_site_obj = self.lookup(target_site_id)
        parent_material_obj = self.lookup(parent_material_id)

        if target_site_obj is None or not isinstance(target_site_obj, Site):
            raise KeyError(f"Unable to create material allocation, the assigned target site \"{target_site_obj}\" could not be found.")
        if parent_material_obj is None or not isinstance(parent_material_obj, Material):
            raise KeyError(f"Unable to create material allocation, the assigned parent material \"{parent_material_id}\" could not be found.")

        material_allocation_obj = None

        # check if there is an existing allocation
        for allocation_id in parent_material_obj.material_allocations:
            try:
                existing_allocation_obj = self.lookup(allocation_id)
            except KeyError:
                print(f"Allocation {allocation_id} does not exist.")
                continue
            if existing_allocation_obj.target_site == target_site_id:
                material_allocation_obj = existing_allocation_obj

        if material_allocation_obj is None:
            material_allocation_obj = MaterialAllocation(
                parent_material=parent_material_id,
                target_site=target_site_id,
                qty_allocated=qty
            )
            material_allocation_obj.set_parent_material(parent_material_obj.id)
            material_allocation_obj.set_target_site(target_site_obj.id)
        else:
            material_allocation_obj.add_allocation(qty)

        self.material_allocations[material_allocation_obj.id] = material_allocation_obj

        target_site_obj.add_action(action)
        parent_material_obj.add_action(action)

        material_allocation_obj.add_action(action)
        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('parent_material_id', parent_material_obj.id)
        action.add_output('target_site_id', target_site_obj.id)
        action.add_output('material_allocation_id', material_allocation_obj.id)

        return material_allocation_obj

    def _create_time_entry(self, action):
        project = action.data['project']
        status = action.data['status']
        target = action.data['target']
        work_start = action.data['work_start']
        work_end = action.data['work_end']
        notes = action.data['notes']
        user_id = action.data['user']

        if not status:
            status = 'Draft'

        user_obj = self.find_user(user_id)

        time_entry_obj = TimeEntry(
            project=project,
            status=status,
            target=target,
            work_start=work_start,
            work_end=work_end,
            notes=notes
        )

        self.time_entries[time_entry_obj.id] = time_entry_obj

        time_entry_obj.add_action(action)
        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('time_entry_id', time_entry_obj.id)

        return time_entry_obj

    def _fulfill_material_allocation(self, action):
        material_allocation_id = action.data['material_allocation_id']
        qty = action.data['qty']
        user_id = action.data['user']

        user_obj = self.find_user(user_id)

        material_allocation_obj = self.lookup(material_allocation_id)
        if not isinstance(material_allocation_obj, MaterialAllocation):
            raise TypeError(f"Provided material allocation ID is of type {type(material_allocation_obj)}")

        material_allocation_obj.qty_fulfilled += qty

        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        material_allocation_obj.add_action(action)

        action.add_output('material_allocation_id', material_allocation_obj.id)

        return material_allocation_obj

    def _receive(self, action):
        user_name = action.data['user']
        project_id = action.data['project_id']
        item_id = action.data['item_id']
        qty = action.data['qty']
        location = action.data['location']
        unique_id = action.data['unique_id']
        # date_str = action.data['date_str']

        try:
            if type(qty) is str:
                qty = int(qty)
        except ValueError:
            print(f"Bad Qty: {action.json()}")
            qty = 0

        if location is None:
            location = 'Default Location'

        user_obj = self.find_user(user_name)

        catalogue_obj = self.ensure_item(item_id)
        item_id = catalogue_obj.item_id

        location_site = self.ensure_site('location', location)
        if catalogue_obj.tracked:
            location_material_obj = self.create_material(location_site, item_id, user_id=user_obj.id)
            location_material_obj.unique_id = unique_id
        else:
            location_material_obj = self.ensure_material(location_site, item_id, user_id=user_obj.id)

        location_material_obj.qty_received += qty
        location_material_obj.qty += qty
        # add user actions
        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        # add actions to history
        location_site.add_action(action)
        location_material_obj.add_action(action)
        catalogue_obj.add_action(action)

        action.add_output('location_id', location_site.id)
        action.add_output('location_material_id', location_material_obj.id)

        if project_id is not None:
            project_site = self.ensure_site('project', project_id)
            project_material_obj = self.ensure_material(project_site, item_id)
            project_material_obj.qty_received += qty
            # add site actions
            project_site.add_action(action)
            # add material actions
            project_material_obj.add_action(action)
            action.add_output('project_id', project_site.id)
            action.add_output('project_material_id', project_material_obj.id)

        return location_material_obj

    def _move_out(self, action):
        user_name = action.data['user']
        project_id = action.data['project_id']
        item_id = action.data['item_id']
        qty = action.data['qty']
        location = action.data['location']

        try:
            if type(qty) is str:
                qty = int(qty)
        except ValueError:
            print(f"Bad Qty: {action.json()}")
            qty = 0

        if location is None:
            location = 'Default Location'

        location = self.ensure_site('location', location)
        project = self.ensure_site('project', project_id)

        location_material_obj = self.ensure_material(location, item_id)
        project_material_obj = self.ensure_material(project, item_id)

        location_material_obj.qty -= qty
        project_material_obj.qty += qty

        # add site actions
        location.add_action(action)
        project.add_action(action)
        # add material actions
        location_material_obj.add_action(action)
        project_material_obj.add_action(action)
        # add catalogue actions
        location_material_obj.item.add_action(action)

        action.add_output('location_id', location.id)
        action.add_output('project_item_id', location_material_obj.id)
        action.add_output('project_id', project.id)
        action.add_output('project_item_id', project_material_obj.id)

        return action

    def _transfer_material(self, action):
        user_name = action.data['user']
        source_id = action.data['source_id']
        target_id = action.data['target_id']
        item_id = action.data['item_id']
        qty = action.data['qty']

        try:
            if type(qty) is str:
                qty = int(qty)
        except ValueError:
            print(f"Bad Qty: {action.json()}")
            qty = 0

        user_obj = self.find_user(user_name)

        source_obj = self.ensure_site('location', source_id)
        target_obj = self.ensure_site('project', target_id)

        item_obj = self.ensure_item(item_id)
        item_id = item_obj.item_id

        source_material_obj = self.ensure_material(source_obj, item_id)
        target_material_obj = self.ensure_material(target_obj, item_id)

        source_material_obj.qty -= qty
        target_material_obj.qty += qty

        # add user actions
        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)
        # add site actions
        source_obj.add_action(action)
        target_obj.add_action(action)
        # add material actions
        source_material_obj.add_action(action)
        target_material_obj.add_action(action)
        # add catalogue actions
        source_material_obj.item.add_action(action)

        action.add_output('source_id', source_obj.id)
        action.add_output('source_item_id', source_material_obj.id)
        action.add_output('target_id', target_obj.id)
        action.add_output('target_item_id', target_material_obj.id)

        return target_material_obj

    def _transfer_all_material(self, action):
        user_id = action.data['user']
        source_id = action.data['source_id']
        target_id = action.data['target_id']

        user_obj = self.find_user(user_id)

        source_obj = self.find_site(source_id)
        target_obj = self.find_site(target_id)

        for material_id in source_obj.material_children:
            source_material_obj = self.lookup(material_id)

            if source_material_obj.item.tracked:
                source_material_obj.set_parent(target_obj.id)
            else:
                target_material_obj = self.ensure_material(site=target_obj, item_id=source_material_obj.item.id)
                target_material_obj.qty += source_material_obj.qty
                source_material_obj.qty = 0
                target_material_obj.add_action(action)

            # add material actions
            source_material_obj.add_action(action)
            # add catalogue actions
            source_material_obj.item.add_action(action)

        # add user actions
        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)
        # add site actions
        source_obj.add_action(action)
        target_obj.add_action(action)

        # add outputs
        action.add_output('user', user_obj.id)
        action.add_output('source_id', source_obj.id)
        action.add_output('target_id', target_obj.id)

        return target_obj

    def _set_site_parent(self, action):
        user_id = action.data['user']
        site_id = action.data['site_id']
        parent_site_id = action.data['parent_site_id']

        user_obj = self.find_user(user_id)
        parent_site_obj = self.find_site(parent_site_id)
        site_obj = self.find_site(site_id)

        went_through = site_obj.attach_site_parent(parent_site_obj)

        parent_site_obj.add_action(action)
        site_obj.add_action(action)
        user_obj.add_action(action)

        action.add_output('user_id', user_obj.id)

        action.add_output('site_id', site_obj.id)
        action.add_output('parent_site_id', parent_site_obj.id)

        if not went_through:
            raise AttributeError("Unable to assign site parent.")

        return site_obj

    def _set_material_parent(self, action):
        user_id = action.data['user']
        material_id = action.data['material_id']
        parent_site_id = action.data['parent_site_id']

        user_obj = self.find_user(user_id)
        parent_site_obj = self.find_site(parent_site_id)
        material_obj = self.lookup(material_id)

        material_obj.set_parent(parent_site_obj.id)

        parent_site_obj.add_action(action)
        material_obj.add_action(action)
        user_obj.add_action(action)

        action.add_output('user_id', user_obj.id)

        action.add_output('material_id', material_obj.id)
        action.add_output('parent_site_id', parent_site_obj.id)

        return material_obj

    def _remove_site_parent(self, action):
        user_id = action.data['user']
        site_id = action.data['site_id']
        parent_site_id = action.data['parent_site_id']

        user_obj = self.find_user(user_id)
        parent_site_obj = self.find_site(parent_site_id)
        site_obj = self.find_site(site_id)

        went_through = site_obj.remove_site_parent(parent_site_obj)

        if not went_through:
            raise AttributeError("Unable to remove site parent. Likely could not find the sites in the child/parent lists.")

        parent_site_obj.add_action(action)
        site_obj.add_action(action)
        user_obj.add_action(action)

        action.add_output('user_id', user_obj.id)

        action.add_output('site_id', site_obj.id)
        action.add_output('parent_site_id', parent_site_obj.id)

        return site_obj

    def _set_inventory(self, action):
        user_id = action.data['user']
        site_id = action.data['site_id']
        item_id = action.data['item_id']
        mat_id = action.data['mat_id']
        qty = action.data['qty']

        # ensures that the qty is actually a qty
        qty = action.str_to_int(qty)

        user_obj = self.find_user(user_id)

        site_obj = self.find_site(site_id)

        if mat_id is None:
            catalogue_item_obj = self.ensure_item(item_id)
            material_obj = self.ensure_material(site_obj, catalogue_item_obj.item_id)
        else:
            material_obj = self.lookup(mat_id)
            if not isinstance(material_obj, Material):
                raise TypeError(f"Expected material object, found {material_obj} of type {type(material_obj)}")

        # make note of what the inventory was previously
        action.add_output('previous_qty', material_obj.qty)
        # change the qty
        material_obj.qty = qty

        action.add_output('site_id', site_obj.id)
        action.add_output('material_id', material_obj.id)

        action.add_output('user_id', user_obj.id)

        material_obj.add_action(action=action)
        site_obj.add_action(action=action)
        user_obj.add_action(action=action)

        return material_obj

    def _patch_generic_obj(self, action):
        user_id = action.data['user']
        obj_id = action.data['obj_id']
        data = action.data['data']

        user_obj = self.find_user(user_id)
        core_obj = self.lookup(obj_id)

        if core_obj is None:
            raise KeyError(f'Object {obj_id} not found.')

        try:
            accessible_attributes = core_obj.accessible_attributes(user_obj.id)
        except AttributeError:
            accessible_attributes = core_obj.accessible_attributes()

        for key, value in data.items():
            if key in accessible_attributes:
                if value == deepcopy(core_obj.__getattribute__(key)):
                    raise AttributeError(f"Value {key} does not differ from existing value")
                action.add_output(f'prev_{key}', deepcopy(core_obj.__getattribute__(key)))
                core_obj.__setattr__(key, value)
            else:
                raise PermissionError(f"Invalid attribute {key}")
                # action.add_output(f'error_{key}', value)

        core_obj.add_action(action)

        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('obj_id', core_obj.id)

        return core_obj

    def _patch_site(self, action):
        user_id = action.data['user']
        site_id = action.data['site_id']
        data = action.data['data']

        user_obj = self.find_user(user_id)
        site_obj = self.find_site(site_id)

        if site_obj is None:
            raise KeyError(f'Site {site_id} not found.')

        for key, value in data.items():
            if key in site_obj.accessible_attributes(user_obj.id):
                if value == deepcopy(site_obj.__getattribute__(key)):
                    raise AttributeError(f"Value {key} does not differ from existing value")
                action.add_output(f'prev_{key}', deepcopy(site_obj.__getattribute__(key)))
                site_obj.__setattr__(key, value)
            else:
                raise PermissionError(f"Invalid attribute {key}")
                # action.add_output(f'error_{key}', value)

        site_obj.add_action(action)

        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('site_id', site_obj.id)

        return site_obj

    def _patch_item(self, action):
        user_id = action.data['user']
        item_id = action.data['item_id']
        data = action.data['data']

        user_obj = self.find_user(user_id)
        item_obj = self.find_item(item_id)

        if item_obj is None:
            raise KeyError(f'Catalogue item {item_id} not found.')

        for key, value in data.items():
            if key in item_obj.accessible_attributes(user_obj.id):
                if value == deepcopy(item_obj.__getattribute__(key)):
                    raise AttributeError(f"Value {key} does not differ from existing value")
                action.add_output(f'prev_{key}', deepcopy(item_obj.__getattribute__(key)))
                item_obj.__setattr__(key, value)
            else:
                raise PermissionError(f"Invalid attribute {key}")
                # action.add_output(f'error_{key}', value)

        item_obj.add_action(action)

        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('item_id', item_obj.id)

        return item_obj

    def _patch_time_entry(self, action):
        user_id = action.data['user']
        time_entry_id = action.data['time_entry_id']
        data = action.data['data']

        user_obj = self.find_user(user_id)
        try:
            time_entry_obj = self.lookup(time_entry_id)
        except KeyError:
            raise KeyError(f'Time entry {time_entry_id} not found.')
        if not isinstance(time_entry_obj, TimeEntry):
            raise KeyError(f'ID provided is not a time entry, it is of the class {type(time_entry_obj)}.')

        for key, value in data.items():
            if key in time_entry_obj.accessible_attributes(user_obj.id):
                if value == deepcopy(time_entry_obj.__getattribute__(key)):
                    raise AttributeError(f"Value {key} does not differ from existing value")
                action.add_output(f'prev_{key}', deepcopy(time_entry_obj.__getattribute__(key)))
                time_entry_obj.__setattr__(key, value)
            else:
                raise PermissionError(f"Invalid attribute {key}")
                # action.add_output(f'error_{key}', value)

        time_entry_obj.add_action(action)

        if user_obj is not None:
            user_obj.add_action(action)
            action.add_output('user_id', user_obj.id)

        action.add_output('time_entry_id', time_entry_obj.id)

        return time_entry_obj

    def _dispense_material(self, action):
        source = action.data['source']
        recipient = action.data['recipient']
        project = action.data['project']
        material = action.data['material']
        user = action.data['user']
        qty = action.data['qty']

        source_obj = self.find_site(source)
        recipient_obj = self.find_user(recipient)
        project_obj = self.find_project(project)
        material_obj = self.lookup(material)

        user_obj = self.find_user(user)

        user_site_obj = self.ensure_user_site(recipient_obj.id)
        project_site_obj = self.ensure_project_site(project_obj.id)

        recipient_obj.add_action(action)
        material_obj.add_action(action)
        project_obj.add_action(action)
        source_obj.add_action(action)
        user_obj.add_action(action)
        project_site_obj.add_action(action)

        if material_obj.unique_id:
            self.set_material_parent(
                user_id=user_obj.id,
                material_id=material_obj.id,
                parent_site_id=user_site_obj.id
            )
            target_material_obj = material_obj
            if not qty:
                qty = material_obj.qty
        else:
            target_material_obj = self.transfer_material(
                user_id=user_obj.id,
                target_id=user_site_obj.id,
                source_id=source_obj.id,
                qty=qty,
                item_id=material_obj.item.id
            )
            target_material_obj.add_action(action)

        mat_allocation_ret = self.create_material_allocation(
            parent_material_id=target_material_obj.id,
            target_site_id=project_site_obj.id,
            qty=qty,
            user_id=user_obj.id
        )

        action.add_output('target_material_id', target_material_obj.id)
        action.add_output('mat_allocation', mat_allocation_ret.id)
        action.add_output('user_site_obj', user_site_obj.id)
        action.add_output('project_site_obj', project_site_obj.id)

        return mat_allocation_ret

    def _deprecate_item(self, action):
        user_id = action.data['user']
        item_id = action.data['item_id']
        correct_item_id = action.data['correct_item_id']

        user_obj = self.find_user(user_id)
        if user_obj is None:
            raise KeyError(f"Could not user item {user_id}")

        item_obj = self.find_item(item_id)
        if item_obj is None:
            raise KeyError(f"Could not find item {item_id}")

        correct_item_obj = self.find_item(correct_item_id)
        if item_obj is None:
            raise KeyError(f"Could not find item {correct_item_obj}")

        if item_obj.id in correct_item_obj.deprecated_items:
            raise AttributeError(f"Item {item_obj.id} has already been deprecated in favour of {correct_item_obj.id}")

        item_obj.correct_item = correct_item_obj.id
        correct_item_obj.deprecated_items.append(item_obj.id)

        # add action history
        user_obj.add_action(action)
        item_obj.add_action(action)
        correct_item_obj.add_action(action)

        # add outputs
        action.add_output('deprecated_item_id', item_obj.id)
        action.add_output('correct_item_id', correct_item_obj.id)

        return action

    def connect_northumberland(self):
        northumberland_site = self.find_site('24-176')

    def ensure_user_site(self, target_user_id, user_id=None):
        """
        :param target_user_id: id of the user object that should have a material site associated with them
        :param user_id: the id of the user calling the function
        :return: site object
        """
        target_user_obj = self.find_user(target_user_id)
        if target_user_obj is None:
            return None
        site_obj = self.find_site(target_user_obj.site)
        if site_obj is not None:
            return site_obj

        new_site_obj = self.create_site(
            site_id=f"User {target_user_obj.id} Material",
            site_type="User",
            user_id=user_id
        )

        target_user_obj.site = new_site_obj.id

        return new_site_obj

    def ensure_project_site(self, project_id, user_id=None):
        """
        :param project_id: id of the project_id object that should have a material site associated with them
        :param user_id: the id of the user calling the function
        :return: site object
        """
        project_obj = self.find_project(project_id)
        if project_obj is None:
            return None
        site_obj = self.find_site(project_obj.site)
        if site_obj is not None:
            return site_obj

        print(f"Nothing found for {project_obj.id}")

        potential_match = self.find_site(project_obj.customer_id)
        if potential_match is not None:
            project_obj.site = potential_match.id
            return potential_match

        new_site_obj = self.create_site(
            site_id=f"Project {project_obj.id} Material",
            site_type="Project",
            user_id=user_id
        )

        project_obj.site = new_site_obj.id

        return new_site_obj


class ContinuousMaterialManager(CoreMaterialManager):
    def __init__(self):
        super().__init__()
        self.site_cache = {}

    def load_instructions(self):
        with open("Resources/ReferenceQueue.json") as file:
            ret = json.load(file)
        return ret['instructions']

    def interpret_legacy_instruction(self, instruct):
        instruct_type = instruct[0].lower()

        actions = []

        if len(instruct) < 10:
            instruct = instruct + [None]*(10 - len(instruct))

        def check_cache(text):
            try:
                return self.site_cache[text]
            except KeyError:
                return text

        def cache(raw, obj_id):
            self.site_cache[raw] = obj_id

        ret = None

        if instruct_type.find('clear') != -1:
            return []
        elif instruct_type.find('rogers receive') != -1:
            date_str, project_id, item_id, qty, po, oracle, user, _, yard = instruct[1:10]
            user_id = None
            project_id = check_cache(project_id)
            ret = self.receive(user_id=user_id, project_id=project_id, item_id=item_id, qty=qty, location=yard, date_str=date_str)
            cache(project_id, ret.output['project_id'])
        elif instruct_type.find('receive') != -1:
            date_str, project_id, item_id, qty, po, oracle, user, _, yard = instruct[1:10]
            user_id = None
            project_id = check_cache(project_id)
            ret = self.receive(user_id=user_id, project_id=project_id, item_id=item_id, qty=qty, location=yard, date_str=date_str)
            cache(project_id, ret.output['project_id'])
        elif instruct_type.find('move') != -1:
            date_str, project_id, item_id, qty, user, recipient, contractor, yard = instruct[1:9]
            user_id = None
            project_id = check_cache(project_id)
            ret = self.move_out(user_id=user_id, project_id=project_id, item_id=item_id, qty=qty, location=yard, date_str=date_str)
            cache(project_id, ret.output['project_id'])

        return ret

    def create_action_from_legacy(self):
        # action = Action()
        pass


if __name__ == '__main__':
    container = ContinuousMaterialManager()
    container.load_json()
    # for item_id, item in container.items.items():
    container.save_json()
