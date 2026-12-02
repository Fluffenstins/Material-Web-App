import os
from dateutil import parser
from flask import Flask, request, render_template, redirect, jsonify, send_file
import flask_login
from werkzeug.utils import secure_filename
from MaterialContainer import ContinuousMaterialManager
from LabelGen import CustomLabel
from MaterialCore import Site, Material, CataloguedItem
from AppCore import Action, User, Role
from STCore import TimeEntry
from functools import wraps
import bcrypt

from MatAppUtils import AppTableData, MaterialTableData, \
    ItemTableData, ActionTableData, ProjectTableData, \
    TimeEntryTableData, FileTableData, STFileTableData, \
    SiteTableData, AllocatedMaterialTableData

from SiteTracker import SiteTrackerExplorer
from GraphAPI import MSDrive
import json
from datetime import datetime

from GalaApp import GALA_SAVE_NAME, load_gala_data, download_gala_data, generate_gala_qr_code, upload_gala_data, async_upload_gala_data, smart_load_submissions

GRAPH_DRIVE = MSDrive()
GRAPH_DRIVE.batch_instructions = False

SITETRACKER_EXPLORER = SiteTrackerExplorer()

UPLOAD_FOLDER = 'Uploads'

template_dir = os.path.abspath('Templates')
app = Flask(__name__, template_folder=template_dir)
app.secret_key = 'dbnfjGYGygJUGYUFYGUGUIYg7Y87G867G87gh8j89ty75F56fd54D54Ds546t7g'
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
login_manager = flask_login.LoginManager()
login_manager.init_app(app)
login_manager.login_view = 'login'

MATERIAL_APP = ContinuousMaterialManager()
MATERIAL_APP.load_json()

USERS = {}


class FlaskUser(flask_login.UserMixin):
    def __init__(self):
        super().__init__()
        self.id = None


@login_manager.user_loader
def user_loader(email):
    internal_user = MATERIAL_APP.find_user(email)
    if internal_user is None:
        return None
    user = FlaskUser()
    user.id = internal_user.id
    return user


@login_manager.request_loader
def request_loader(request_obj):
    email = request_obj.form.get('email')
    if email in USERS:
        return USERS[email]

    internal_user = MATERIAL_APP.find_user(email)
    if internal_user is None:
        return None

    user = FlaskUser()
    user.id = internal_user.id
    return user


def create_verification_hash(example_user_obj):
    # we want the hash to naturally expire, in this case it lasts until the end of the day
    # we use the password, because we want this verification to expire once the password changes
    date_str = datetime.now().strftime("|%d/%m/%Y|")
    encoded_password = (example_user_obj.password + date_str).encode('utf-8')
    verification_bytes = bcrypt.hashpw(encoded_password, bcrypt.gensalt(12))
    verification_str = verification_bytes.decode('utf-8')
    return verification_str


def check_verification_hash(example_user_obj, provided_hash):
    try:
        date_str = datetime.now().strftime("|%d/%m/%Y|")
        encoded_provided_hash = provided_hash.encode('utf-8')
        password_bytes = (example_user_obj.password + date_str).encode('utf-8')
        ret = bcrypt.checkpw(password_bytes, encoded_provided_hash)
    except ValueError:
        return False
    return ret


def list_all_sites():
    site_objs = [{'id': key, 'text': val.path} for key, val in MATERIAL_APP.sites.items()]
    site_objs = sorted(site_objs, key=lambda x: x['text'])
    return site_objs


def list_all_people():
    user_objs = [{'id': key, 'text': val.display_name} for key, val in MATERIAL_APP.users.items()]
    user_objs = sorted(user_objs, key=lambda x: x['text'])
    return user_objs


def list_all_catalogue_items():
    valid_ids = {val.get_item().id for key, val in MATERIAL_APP.items.items()}
    catalogue_objs = [{'id': key, 'text': f"{MATERIAL_APP.items[key].nubuild_id} : {MATERIAL_APP.items[key].item_id}"} for key in valid_ids]
    catalogue_objs = sorted(catalogue_objs, key=lambda x: x['text'])
    return catalogue_objs


def list_all_projects():
    project_objs = [{'id': key, 'text': project.display_name} for key, project in MATERIAL_APP.projects.items()]
    project_objs = sorted(project_objs, key=lambda x: x['text'])
    return project_objs


def generate_field_material_table(user_id, target_site_id=None):
    try:
        user_obj = MATERIAL_APP.find_user(user_id)
        user_site = MATERIAL_APP.find_site(user_obj.site)
        if user_site is None:
            return None
    except AttributeError:
        return None

    if target_site_id is not None:
        target_site_id = MATERIAL_APP.find_site(target_site_id).id

    material_list = [MATERIAL_APP.lookup(i) for i in user_site.material_children]

    table_data = AllocatedMaterialTableData(material_list, target_site_id=target_site_id)

    return table_data


def deprecated_list_action_history_breakdown(obj):
    action_objs = []
    for i in obj.action_history[::-1]:
        try:
            action_objs.append(MATERIAL_APP.lookup(i))
        except KeyError:
            continue
    action_history = [{'id': i.id, 'text': i.display_text()} for i in action_objs]
    return action_history


def list_action_history_breakdown(obj):
    action_objs = []
    for i in obj.action_history[::-1]:
        try:
            action_objs.append(MATERIAL_APP.lookup(i))
        except KeyError:
            continue
    action_table = ActionTableData(action_objs)
    return action_table


def list_header_options(user_id):
    header_permission_pairs = {
        'Home':         (['edit_test'], "window.location.href='/fieldHome'"),
        'Locations':    (['read_location', 'edit_site', 'read_site', 'read_all', 'edit_all'], "window.location.href='/locations'"),
        'Projects':     (['read_project', 'read_site', 'edit_site', 'read_all', 'edit_all'], "window.location.href='/projects'"),
        'Contractors':  (['read_contractor', 'read_site', 'edit_site', 'read_all', 'edit_all'], "window.location.href='/contractorSites'"),
        'Stages':       (['read_stage', 'read_site', 'edit_site', 'read_all', 'edit_all'], "window.location.href='/stages'"),
        'Items':        (['read_catalogue_item', 'edit_catalogue_item', 'read_all', 'edit_all'], "window.location.href='/items'"),
        'Users':        (['read_user', 'edit_user', 'read_all', 'edit_all'], "window.location.href='/users'"),
        'Roles':        (['read_role', 'edit_role', 'read_all', 'edit_all'], "window.location.href='/roles'"),
        'Create Site':  (['create_site', 'edit_site', 'edit_all'], "window.location.href='/createSite'"),
        'Create Item':  (['create_item', 'edit_catalogue_item', 'edit_all'], "window.location.href='/createItem'"),
        'Login as User':(['login_as_other'], "window.location.href='/loginAsUser'"),
        'Maintenance':  (['set_maintenance'], "window.location.href='/setMaintenance'"),
        'Gala List':  (['edit_gala'], "window.location.href='/gala/list'")
    }
    header_permission_pairs = {
        key: val for key, val in header_permission_pairs.items()
        if MATERIAL_APP.check_permission(user_id=user_id, permission_ids=val[0])
    }
    return header_permission_pairs


def find_user_sitetracker_record(user_obj):
    name = user_obj.display_name
    for old, new in [['ñ', 'n']]:
        name = name.replace(old, new)
    try:
        ret = SITETRACKER_EXPLORER.find_user_resource(name)
    except KeyError:
        name += " - Training"
        ret = SITETRACKER_EXPLORER.find_user_resource(name)
    return ret


def update_project(st_project):
    """
    Whenever a project's data is incidentally collected, it is good to update the project records internally.
    :param st_project:
    :return:
    """
    nb_id = st_project['NuBuild_Project_ID__c']
    status = st_project['sitetracker__Project_Status__c']
    customer_id = st_project['Customer_Project_ID__c']
    location = st_project['Location__c']
    parent_project_st_id = st_project['Parent_Project__c']
    st_id = st_project['Id']

    project = MATERIAL_APP.find_project(st_project['Id'])
    if project is None:
        MATERIAL_APP.create_project(
            status=status,
            customer_id=customer_id,
            nb_id=nb_id,
            st_id=st_id,
            location=location
        )
        return

    data_to_change = {}

    if nb_id != project.nb_id: data_to_change['nb_id'] = nb_id
    if status != project.status: data_to_change['status'] = status
    if customer_id != project.customer_id: data_to_change['customer_id'] = customer_id
    if location != project.location: data_to_change['location'] = location
    if st_id != project.st_id: data_to_change['st_id'] = st_id

    if data_to_change:
        print(f"Changing : {data_to_change}")
        MATERIAL_APP.patch_generic_obj(obj_id=project.id, data=data_to_change, user_id=None)


@app.before_request
def check_maintenance_mode():

    if os.environ.get('MAINTENANCE_MODE') == '1':
        # You can bypass specific routes (like an admin dashboard) here
        if request.path in ['/api/setMaintenanceMode', '/setMaintenance', '/api/dbBackup', '/login']:
            return None
        return render_template(
            "MaintenancePage.html"
        )
    return None


def permission_required(permission_ids):
    app.app_context()
    def decorator(f):
        @wraps(f)
        def decorated_function(*args, **kwargs):
            user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
            user_id = user_obj.id
            if not MATERIAL_APP.check_permission(user_id, permission_ids=permission_ids):
                return redirect('/permissionDenied')
            return f(*args, **kwargs)
        return decorated_function
    return decorator


@app.route("/")
def home_page():
    obj_id = request.args.get('obj_id', default="")
    from_qr = request.args.get('from_qr', default="")

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    def default_redirect():
        if user_obj is not None:
            return redirect(f"/user?user_id={user_obj.id}")
        return redirect("/sites")

    try:
        obj = MATERIAL_APP.lookup(obj_id)
    except KeyError:
        return default_redirect()

    if isinstance(obj, Site):
        if obj.is_intermediate and from_qr != '':
            return redirect(f"/intermediateSite?site_id={obj_id}")
        return redirect(f"/site?site_id={obj_id}")

    redirects = [
        [Material, f"/material?item_id={obj_id}"],
        [Action, f"/action?action_id={obj_id}"],
        [User, f"/user?user_id={obj_id}"],
        [CataloguedItem, f"/catalogue?item_id={obj_id}"],
        [Role, f"/role?role_id={obj_id}"]
    ]

    for data_type, redirect_link in redirects:
        if isinstance(obj, data_type):
            return redirect(redirect_link)

    return default_redirect()


@app.route("/permissionDenied")
def permission_denied_url():
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "PermissionDeniedPage.html",
        user_obj=user_obj,
        current_tab="Permission Denied",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/material")
@flask_login.login_required
@permission_required(['edit_material', 'edit_all', 'read_all', 'read_material'])
def material_url():
    item_id = request.args.get('item_id', default="")
    material_obj = MATERIAL_APP.lookup(item_id)

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
        action_history = list_action_history_breakdown(material_obj)

    except AttributeError:
        user_obj = None
        action_history = 'N/A'

    return render_template(
        "MaterialPage.html",
        qr_code_url=f"{request.url_root}downloadQRCode?obj_id={material_obj.id}",
        material_obj=material_obj,
        user_obj=user_obj,
        action_history=action_history,
        current_tab="Material",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/createSite")
@flask_login.login_required
@permission_required(['create_site', 'edit_site', 'edit_all'])
def create_site_url():
    parent_id = request.args.get('parent_id', default="")
    try:
        parent_site_name = MATERIAL_APP.find_site(parent_id).path
    except AttributeError:
        parent_site_name = ""

    site_type_options = [
        {'id': 'location', 'text': 'location'},
        {'id': 'project', 'text': 'project'},
        {'id': 'contractor', 'text': 'contractor'}
    ]

    site_objs = list_all_sites()
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "CreateSitePage.html",
        user_obj=user_obj,
        current_tab="Create Site",
        parent_sites=site_objs,
        site_type_options=site_type_options,
        parent_site_name=parent_site_name,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/createItem")
@flask_login.login_required
@permission_required(['create_catalogue_item', 'edit_catalogue_item', 'edit_all'])
def create_item_url():

    item_type_options = [
        {'id': '1', 'text': 'Misc'},
        {'id': '2', 'text': 'Consumables'},
        {'id': '3', 'text': 'Duct'},
        {'id': '4', 'text': 'Vaults'},
        {'id': '5', 'text': 'Endcaps'},
        {'id': '6', 'text': 'Connectors'},
        {'id': '7', 'text': 'Buried Microcable'},
        {'id': '8', 'text': 'Aerial Microcable'},
        {'id': '9', 'text': 'Drop Cable'},
        {'id': '10', 'text': 'Splicing Tray'},
        {'id': '11', 'text': 'Splitters'},
        {'id': '12', 'text': 'Tie wraps'},
        {'id': '13', 'text': 'Tape'},
        {'id': '14', 'text': 'OLT'}
        ]

    supplier_options = MATERIAL_APP.supplier_options

    # site_objs = list_all_sites()
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "CreateCatalogueItem.html",
        user_obj=user_obj,
        current_tab="Create Item",
        item_type_options=item_type_options,
        supplier_options=supplier_options,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/editItem")
@flask_login.login_required
@permission_required(['edit_catalogue_item', 'edit_all'])
def edit_item_url():
    item_id = request.args.get('item_id', default="")
    try:
        item_obj = MATERIAL_APP.find_item(item_id)
    except AttributeError:
        return redirect(f"/createItem")

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "EditCatalogueItem.html",
        user_obj=user_obj,
        item_obj=item_obj,
        current_tab="Edit Item",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/editCoreObj")
@flask_login.login_required
@permission_required(['edit_all'])
def edit_core_obj_url():
    item_id = request.args.get('obj_id', default="")

    try:
        core_obj = MATERIAL_APP.find_item(item_id)
    except AttributeError:
        return redirect(f"/")

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "GenericObjectEdit.html",
        user_obj=user_obj,
        core_obj=core_obj,
        current_tab="Edit Item",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/user")
@flask_login.login_required
@permission_required(['read_self', 'read_user', 'read_all', 'edit_all'])
def user_url():
    user_id = request.args.get('user_id', default="")
    displayed_user_obj = MATERIAL_APP.lookup(user_id)

    is_viewing_self = False

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
        action_history = list_action_history_breakdown(displayed_user_obj)
        role_objs = [{'id': role_id, 'text': role_obj.display_name} for role_id, role_obj in MATERIAL_APP.roles.items()]
    except AttributeError:
        user_obj = None
        action_history = 'N/A'
        role_objs = 'N/A'


    print(user_obj.id, displayed_user_obj.id, user_obj.id == displayed_user_obj.id)
    if user_obj.id == displayed_user_obj.id:
        is_viewing_self = True

    if not (is_viewing_self or MATERIAL_APP.check_permission(user_obj.id, ['read_user', 'read_all', 'edit_all'])):
        return jsonify({"error": "Permission denied"}), 403

    return render_template(
        "UserPage.html",
        qr_code_url=f"{request.url_root}downloadQRCode?obj_id={displayed_user_obj.id}",
        displayed_user_obj=displayed_user_obj,
        user_obj=user_obj,
        action_history=action_history,
        role_objs=role_objs,
        current_tab="User",
        is_viewing_self=is_viewing_self,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/chart")
def user_chart_url():
    return render_template(
        "ChartTemplate.html"
    )


@app.route("/catalogue")
@flask_login.login_required
@permission_required(['read_catalogue_item', 'edit_catalogue_item', 'edit_all', 'read_all'])
def catalogue_url():
    item_id = request.args.get('item_id', default="")
    catalogue_item_obj = MATERIAL_APP.lookup(item_id)

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
        action_history = list_action_history_breakdown(catalogue_item_obj)
    except AttributeError:
        user_obj = None
        action_history = 'N/A'

    live_material_references = [i for _, i in MATERIAL_APP.material.items() if i.item.id == item_id]
    live_material_references = sorted(live_material_references, key=lambda x: MATERIAL_APP.lookup(x.parent_site).path)
    linked_material_table = AppTableData("Linked Material", columns=('Path', 'Qty', 'Type'))
    for row in live_material_references:
        try:
            parent_site = MATERIAL_APP.lookup(row.parent_site)
            parent_path = parent_site.path
            site_type = parent_site.site_type.capitalize()
        except KeyError:
            parent_path = None
            site_type = None
        linked_material_table.add_row([parent_path, row.qty, site_type], row_link=f'/?obj_id={row.parent_site}')

    aliases = [MATERIAL_APP.lookup(i) for i in catalogue_item_obj.deprecated_items]
    aliases = sorted(aliases, key=lambda x: x.item_id)
    aliases = [{'id': i.id, 'text': i.item_id} for i in aliases]

    deprecated_status = catalogue_item_obj.correct_item is not None

    return render_template(
        "CataloguePage.html",
        qr_code_url=f"{request.url_root}downloadQRCode?obj_id={catalogue_item_obj.id}",
        catalogue_item_obj=catalogue_item_obj,
        aliases=aliases,
        linked_material_table=linked_material_table,
        user_obj=user_obj,
        action_history=action_history,
        deprecated_status=deprecated_status,
        current_tab="Catalogue Item",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/action")
@flask_login.login_required
@permission_required(['read_action', 'edit_action', 'edit_all'])
def action_url():
    action_id = request.args.get('action_id', default="")
    action_obj = MATERIAL_APP.lookup(action_id)
    try:
        action_user_obj = MATERIAL_APP.lookup(action_obj.user)
    except KeyError:
        action_user_obj = None

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    interpreted_data = {}

    for key, value in action_obj.data.items():
        interpreted_data[key] = [value]

    interpreted_output = {}

    for key, value in action_obj.output.items():
        try:
            interpreted_output[key] = [
                MATERIAL_APP.lookup(value).display_name,
                f"{request.url_root}?obj_id={value}"
            ]
        except AttributeError:
            interpreted_output[key] = [value]
        except KeyError:
            interpreted_output[key] = [value]

    return render_template(
        "ActionPage.html",
        qr_code_url=f"{request.url_root}downloadQRCode?obj_id={action_obj.id}",
        action_obj=action_obj,
        user_obj=user_obj,
        action_user_obj=action_user_obj,
        current_tab="Action",
        interpreted_data=interpreted_data,
        interpreted_output=interpreted_output,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/comments")
@flask_login.login_required
@permission_required(['read_comment', 'edit_comment', 'edit_all'])
def comments_url():
    parent_id = request.args.get('parent_id', default="")
    parent_obj = MATERIAL_APP.lookup(parent_id)

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    comment_objs = [MATERIAL_APP.lookup(i) for i in parent_obj.comments[::-1]]
    print(comment_objs)

    return render_template(
        "CommentsPage.html",
        qr_code_url=f"{request.url_root}comments?parent_id={parent_obj.id}",
        parent_obj=parent_obj,
        user_obj=user_obj,
        comment_objs=comment_objs,
        current_tab="Comments",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/site")
@flask_login.login_required
@permission_required(['read_site', 'edit_site', 'edit_all'])
def site_url():
    site_id = request.args.get('site_id', default="")
    try:
        site_obj = MATERIAL_APP.lookup(site_id)
    except KeyError:
        site_obj = MATERIAL_APP.find_site(site_id)
    if site_obj is not None:
        material_children = MaterialTableData(sorted([
            MATERIAL_APP.lookup(i)
            for i in site_obj.material_children
        ], key=lambda x: x.id))
        # material_children = sorted([
        #     {'id': MATERIAL_APP.lookup(i).id, 'text': MATERIAL_APP.lookup(i).display_name}
        #     for i in site_obj.material_children
        # ], key=lambda x: x['text'])

        parent_sites = sorted([
            {'id': MATERIAL_APP.lookup(i).id, 'text': MATERIAL_APP.lookup(i).name}
            for i in site_obj.parent_site_ids
        ], key=lambda x: x['text'])
        site_children = sorted([
            {'id': MATERIAL_APP.lookup(i).id, 'text': MATERIAL_APP.lookup(i).name}
            for i in site_obj.site_children
        ], key=lambda x: x['text'])
        action_history = list_action_history_breakdown(site_obj)
    else:
        # site_id = "Not Found"
        # address = "N/A"
        material_children = "N/A"
        site_children = "N/A"
        parent_sites = "N/A"
        action_history = "N/A"
        # site_type = "N/A"

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    if site_obj.is_intermediate:
        return render_template(
            "StagePage.html",
            qr_code_url=f"{request.url_root}downloadQRCode?obj_id={site_obj.id}",
            set_parent_url=f"{request.url_root}setSiteParent?site_id={site_obj.id}",
            site_obj=site_obj,
            material_children=material_children,
            parent_sites=parent_sites,
            site_children=site_children,
            action_history=action_history,
            user_obj=user_obj,
            current_tab="Site",
            header_options=list_header_options(user_obj.id)
        )
    if site_obj.site_type == 'material':
        return redirect(f"/material?item_id={MATERIAL_APP.lookup(site_obj.material_children[0]).id}")
    return render_template(
        "SitePage.html",
        qr_code_url=f"{request.url_root}downloadQRCode?obj_id={site_obj.id}",
        set_parent_url=f"{request.url_root}setSiteParent?site_id={site_obj.id}",
        create_sub_site_url=f"{request.url_root}createSite?parent_id={site_obj.id}",
        site_obj=site_obj,
        material_children=material_children,
        parent_sites=parent_sites,
        site_children=site_children,
        action_history=action_history,
        user_obj=user_obj,
        current_tab="Site",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/intermediateSite")
@flask_login.login_required
@permission_required(['read_stage', 'read_site', 'edit_stage', 'edit_site', 'edit_all'])
def intermediate_site_url():
    site_id = request.args.get('site_id', default="")
    try:
        site_obj = MATERIAL_APP.lookup(site_id)
    except KeyError:
        site_obj = MATERIAL_APP.find_site(site_id)

    if site_obj is not None:
        material_children = sorted([{'id': MATERIAL_APP.lookup(i).id, 'text': MATERIAL_APP.lookup(i).item.item_id} for i in site_obj.material_children], key=lambda x: x['text'])
        parent_sites = sorted([{'id': MATERIAL_APP.lookup(i).id, 'text': MATERIAL_APP.lookup(i).name} for i in site_obj.parent_site_ids], key=lambda x: x['text'])
        site_children = sorted([{'id': MATERIAL_APP.lookup(i).id, 'text': MATERIAL_APP.lookup(i).name} for i in site_obj.site_children], key=lambda x: x['text'])
        action_history = list_action_history_breakdown(site_obj)
    else:
        material_children = "N/A"
        site_children = "N/A"
        parent_sites = "N/A"
        action_history = "N/A"

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "IntermediateSite.html",
        qr_code_url=f"{request.url_root}downloadQRCode?obj_id={site_obj.id}",
        set_parent_url=f"{request.url_root}setSiteParent?site_id={site_obj.id}",
        site_obj=site_obj,
        material_children=material_children,
        parent_sites=parent_sites,
        site_children=site_children,
        action_history=action_history,
        user_obj=user_obj,
        current_tab="Site",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/setSiteParent", methods=['GET'])
@flask_login.login_required
@permission_required(['edit_site', 'edit_site_parent', 'edit_all'])
def set_site_parent_page():
    site_id = request.args.get('site_id', default="")
    parent_site_id = request.args.get('site_parent', default="")
    print(site_id)

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    site_obj = MATERIAL_APP.find_site(site_id)

    parent_site_obj = MATERIAL_APP.find_site(parent_site_id)

    if None not in (user_obj, site_obj, parent_site_obj):
        need_to_set_parent = True
        for parent_site_id in site_obj.parent_site_ids:
            if parent_site_id == parent_site_obj.id:
                need_to_set_parent = False
                continue
            MATERIAL_APP.remove_site_parent(user_obj.id, site_obj.id, parent_site_id)
        if need_to_set_parent:
            MATERIAL_APP.set_site_parent(user_obj.id, site_obj.id, parent_site_obj.id)
        return redirect(f"/site?site_id={parent_site_id}")

    site_objs = list_all_sites()

    return render_template(
        "SetSiteParentPage.html",
        site_url=f"{request.url_root}/?obj_id={site_obj.id}",
        site_obj=site_obj,
        user_obj=user_obj,
        site_objs=site_objs,
        current_tab="Site",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/setMaterialParent", methods=['GET'])
@flask_login.login_required
@permission_required(['edit_material', 'edit_material_parent', 'edit_all'])
def set_material_parent_page():
    material_id = request.args.get('material_id', default="")
    parent_site_id = request.args.get('site_parent', default="")
    print(material_id)

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    material_obj = MATERIAL_APP.lookup(material_id)

    parent_site_obj = MATERIAL_APP.find_site(parent_site_id)

    # if None not in (user_obj, material_obj, parent_site_obj):
    #     need_to_set_parent = True
    #     for parent_site_id in material_obj.parent_site_ids:
    #         if parent_site_id == parent_site_obj.id:
    #             need_to_set_parent = False
    #             continue
    #         MATERIAL_APP.remove_site_parent(user_obj.id, material_obj.id, parent_site_id)
    #     if need_to_set_parent:
    #         MATERIAL_APP.set_site_parent(user_obj.id, material_obj.id, parent_site_obj.id)
    #     return redirect(f"/site?site_id={parent_site_id}")

    site_objs = list_all_sites()

    return render_template(
        "SetMaterialParentPage.html",
        site_url=f"{request.url_root}/?obj_id={material_obj.id}",
        material_obj=material_obj,
        user_obj=user_obj,
        site_objs=site_objs,
        current_tab="Site",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/setSiteDestination", methods=['GET'])
@flask_login.login_required
@permission_required(['edit_site', 'edit_stage', 'edit_all'])
def set_site_destination_page():
    site_id = request.args.get('site_id', default="")
    destination_site_id = request.args.get('destination_id', default="")

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    site_obj = MATERIAL_APP.find_site(site_id)
    destination_obj = MATERIAL_APP.find_site(destination_site_id)

    print(f"destination {(user_obj, site_obj, destination_obj, destination_site_id)}")

    if None not in (user_obj, site_obj, destination_obj):
        MATERIAL_APP.patch_site(user_id=user_obj.id, site_id=site_obj.id, data={'destination_site': destination_obj.id})
        return redirect(f"/site?site_id={site_obj.id}")

    site_objs = list_all_sites()

    return render_template(
        "SetSiteDestinationPage.html",
        site_url=f"{request.url_root}/?obj_id={site_obj.id}",
        site_obj=site_obj,
        destination_obj=destination_obj,
        user_obj=user_obj,
        site_objs=site_objs,
        current_tab="Site",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/receive", methods=['GET'])
@flask_login.login_required
@permission_required(['edit_material', 'edit_all'])
def receive_material_page():
    location_id = request.args.get('location_id', default="")
    project_id = request.args.get('project_id', default="")
    catalogue_id = request.args.get('item_id', default="")
    site_id = request.args.get('site_id', default="")
    if site_id is not None:
        site_obj = MATERIAL_APP.find_site(site_id)
        if site_obj.site_type == 'project':
            project_id = site_obj.id
        elif site_obj.site_type == 'location':
            location_id = site_obj.id

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    location_obj = MATERIAL_APP.find_site(location_id)
    project_obj = MATERIAL_APP.find_site(project_id)
    catalogue_obj = MATERIAL_APP.find_item(catalogue_id)

    site_objs = list_all_sites()
    catalogue_objs = list_all_catalogue_items()

    return render_template(
        "ReceiveMaterialPage.html",
        location_obj=location_obj,
        project_obj=project_obj,
        catalogue_obj=catalogue_obj,
        user_obj=user_obj,
        site_objs=site_objs,
        catalogue_objs=catalogue_objs,
        current_tab="Receive",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/transfer", methods=['GET'])
@flask_login.login_required
@permission_required(['edit_material', 'edit_all'])
def transfer_material_page():
    source_site_id = request.args.get('source_id', default="")
    target_site_id = request.args.get('target_id', default="")
    catalogue_id = request.args.get('item_id', default="")

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    source_obj = MATERIAL_APP.find_site(source_site_id)
    target_obj = MATERIAL_APP.find_site(target_site_id)
    catalogue_obj = MATERIAL_APP.find_item(catalogue_id)

    print(source_obj, target_obj, catalogue_obj)

    site_objs = list_all_sites()
    catalogue_objs = list_all_catalogue_items()

    return render_template(
        "TransferMaterialPage.html",
        source_obj=source_obj,
        target_obj=target_obj,
        catalogue_obj=catalogue_obj,
        user_obj=user_obj,
        site_objs=site_objs,
        catalogue_objs=catalogue_objs,
        current_tab="Transfer Material",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/dispense", methods=['GET'])
@flask_login.login_required
@permission_required(['edit_material', 'edit_all'])
def dispense_material_page():
    source_site_id = request.args.get('source_id', default="")
    target_site_id = request.args.get('target_id', default="")
    material_id = request.args.get('mat_id', default="")

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    source_obj = MATERIAL_APP.find_site(source_site_id)
    target_obj = MATERIAL_APP.find_site(target_site_id)
    material_obj = MATERIAL_APP.find_item(material_id)

    print(source_obj.path, target_obj, material_obj)

    site_objs = list_all_sites()
    person_objs = list_all_people()
    # catalogue_objs = list_all_catalogue_items()
    material_objects = [{'id': i, 'text': MATERIAL_APP.lookup(i).display_name} for i in source_obj.material_children]
    project_objs = list_all_projects()

    return render_template(
        "DispenseMaterialPage.html",
        source_obj=source_obj,
        target_obj=target_obj,
        material_obj=material_obj,
        user_obj=user_obj,
        site_objs=site_objs,
        person_objs=person_objs,
        project_objs=project_objs,
        material_objects=material_objects,
        current_tab="Dispense Material",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/sites")
@flask_login.login_required
@permission_required(['read_site', 'read_all', 'edit_site', 'edit_all'])
def sites_directory_url():

    # site_objs = [{'id': key, 'text': val.site_id} for key, val in MATERIAL_APP.sites.items()]
    # site_objs = sorted(site_objs, key=lambda x: x['text'])

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    site_objs = [i for _, i in MATERIAL_APP.sites.items()]
    site_table = SiteTableData(site_objs)

    return render_template(
        "SitesDirectory.html",
        current_tab="Sites",
        site_table=site_table,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/locations")
@flask_login.login_required
@permission_required(['read_location', 'read_site', 'edit_site', 'read_all', 'edit_all'])
def locations_directory_url():

    # site_objs = [{'id': key, 'text': val.path} for key, val in MATERIAL_APP.sites.items() if val.site_type == 'location' and len(val.parent_site_ids) == 0]
    # site_objs = sorted(site_objs, key=lambda x: x['text'])

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    site_objs = [i for _, i in MATERIAL_APP.sites.items() if i.site_type == 'location' and len(i.parent_site_ids) == 0]
    site_table = SiteTableData(site_objs)

    return render_template(
        "SitesDirectory.html",
        current_tab="Locations",
        site_table=site_table,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/contractorSites")
@flask_login.login_required
@permission_required(['read_contractor', 'read_site', 'edit_site', 'read_all', 'edit_all'])
def contractor_sites_directory_url():

    # site_objs = [{'id': key, 'text': val.path} for key, val in MATERIAL_APP.sites.items()]
    # site_objs = sorted(site_objs, key=lambda x: x['text'])

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    site_objs = [i for _, i in MATERIAL_APP.sites.items() if i.site_type == 'contractor' and len(i.parent_site_ids) == 0]
    site_table = SiteTableData(site_objs)

    return render_template(
        "SitesDirectory.html",
        current_tab="Contractors",
        site_table=site_table,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/peopleSites")
@flask_login.login_required
@permission_required(['read_person', 'read_site', 'edit_site', 'read_all', 'edit_all'])
def person_sites_directory_url():

    site_objs = [{'id': key, 'text': val.path} for key, val in MATERIAL_APP.sites.items() if val.site_type == 'person' and len(val.parent_site_ids) == 0]
    site_objs = sorted(site_objs, key=lambda x: x['text'])

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "SitesDirectory.html",
        current_tab="People",
        site_objs=site_objs,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/fleetSites")
@flask_login.login_required
@permission_required(['read_fleet', 'read_site', 'edit_site', 'read_all', 'edit_all'])
def fleet_sites_directory_url():

    site_objs = [{'id': key, 'text': val.path} for key, val in MATERIAL_APP.sites.items() if val.site_type == 'fleet' and len(val.parent_site_ids) == 0]
    site_objs = sorted(site_objs, key=lambda x: x['text'])

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "SitesDirectory.html",
        current_tab="Fleet",
        site_objs=site_objs,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/projects")
@flask_login.login_required
@permission_required(['read_project', 'read_site', 'edit_site', 'read_all', 'edit_all'])
def projects_directory_url():

    # site_objs = [{'id': key, 'text': val.site_id} for key, val in MATERIAL_APP.sites.items() if val.site_type == 'project']
    # site_objs = sorted(site_objs, key=lambda x: x['text'])

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    site_objs = [i for _, i in MATERIAL_APP.sites.items() if i.site_type == 'project']
    site_table = SiteTableData(site_objs)

    return render_template(
        "SitesDirectory.html",
        current_tab="Projects",
        site_table=site_table,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/users")
@flask_login.login_required
@permission_required(['read_user', 'edit_user', 'read_all', 'edit_all'])
def users_directory_url():

    site_objs = [{'id': key, 'text': val.display_name} for key, val in MATERIAL_APP.users.items()]
    site_objs = sorted(site_objs, key=lambda x: x['text'])

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "UserDirectory.html",
        current_tab="Users",
        user_objs=site_objs,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/items")
@flask_login.login_required
@permission_required(['read_catalogue_item', 'edit_catalogue_item', 'read_all', 'edit_all'])
def items_directory_url():

    # catalogue_item_objs = [{'id': key, 'text': val.display_name} for key, val in MATERIAL_APP.items.items()]
    # catalogue_item_objs = sorted(catalogue_item_objs, key=lambda x: x['text'])

    catalogue_item_objs = [val for key, val in MATERIAL_APP.items.items()]
    catalogue_item_table = ItemTableData(catalogue_item_objs)

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "CatalogueItemDirectory.html",
        current_tab="Items",
        catalogue_item_table=catalogue_item_table,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/roles")
@flask_login.login_required
@permission_required(['read_role', 'edit_role', 'read_all', 'edit_all'])
def roles_directory_url():
    role_objs = [{'id': key, 'text': val.display_name} for key, val in MATERIAL_APP.roles.items()]
    role_objs = sorted(role_objs, key=lambda x: x['text'])

    print(role_objs)

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "RoleDirectory.html",
        current_tab="Roles",
        role_objs=role_objs,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/role")
@flask_login.login_required
@permission_required(['read_role', 'edit_role', 'read_all', 'edit_all'])
def role_url():
    role_id = request.args.get('role_id', default="")
    role_obj = MATERIAL_APP.lookup(role_id)

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
        action_history = list_action_history_breakdown(role_obj)
    except AttributeError:
        user_obj = None
        action_history = 'N/A'

    return render_template(
        "RolePage.html",
        # qr_code_url=f"{request.url_root}downloadQRCode?obj_id={role_obj.id}",
        role_obj=role_obj,
        user_obj=user_obj,
        action_history=action_history,
        current_tab="Role",
        header_options=list_header_options(user_obj.id)
    )


@app.route("/setMaintenance")
@flask_login.login_required
@permission_required(['set_maintenance'])
def set_maintenance_url():

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "SetMaintenanceModePage.html",
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/stages")
@flask_login.login_required
@permission_required(['read_stage', 'read_site', 'edit_site', 'edit_all', 'read_all'])
def stages_directory_url():

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    site_objs = [i for _, i in MATERIAL_APP.sites.items() if i.site_type == 'intermediate']
    site_table = SiteTableData(site_objs)

    return render_template(
        "SitesDirectory.html",
        current_tab="Stages",
        site_table=site_table,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route("/stage")
@flask_login.login_required
@permission_required(['read_stage', 'read_site', 'edit_site', 'edit_all', 'read_all'])
def stage_url():
    source_site_id = request.args.get('source_id', default="")
    target_site_id = request.args.get('target_id', default="")
    catalogue_id = request.args.get('item_id', default="")

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if not target_site_id:
        # find most recent intermediate site for user
        active_staging_sites = []
        for _, site_obj in MATERIAL_APP.sites.items():
            owner = site_obj.owner
            if owner is None:
                continue
            if site_obj.status != 'stage':
                continue
            if owner.id != user_obj.id:
                continue
            active_staging_sites.append(site_obj)

        if len(active_staging_sites) == 0:
            counter = 0
            stage_name = f"Stage {counter}"
            while MATERIAL_APP.find_site(stage_name) is not None:
                counter += 1
                stage_name = f"Stage {counter}"
            stage_obj = MATERIAL_APP.create_site(
                site_id=stage_name,
                site_type='intermediate',
                status='stage',
                user_id=user_obj.id
            )
            print(f"Creating Stage: {stage_obj.id} : {stage_obj.display_name}")
        else:
            stage_obj = sorted(active_staging_sites, key=lambda x: parser.parse(x.creation_date))[-1]
            print(f"Found Stage: {stage_obj.id} : {stage_obj.display_name}")
    else:
        stage_obj = MATERIAL_APP.find_site(target_site_id)
        print(f"Defaulting to Stage: {stage_obj.id} : {stage_obj.display_name}")

    source_obj = MATERIAL_APP.find_site(source_site_id)

    catalogue_obj = MATERIAL_APP.find_item(catalogue_id)

    args = "&".join([f"{key}={val.id}" for key, val in {'source_id': source_obj, 'target_id': stage_obj, 'item_id': catalogue_obj}.items() if val is not None])

    return redirect(
        f'/transfer?{args}')


@app.route("/downloadQRCode")
def download_qr_code():
    obj_id = request.args.get('obj_id', default=None)
    obj = MATERIAL_APP.lookup(obj_id)
    label = CustomLabel(obj.display_name, f"{request.root_url}?obj_id={obj.id}&from_qr=true")
    label.save(path='label')
    return send_file(
        'label.pdf',
        as_attachment=True,
        download_name=f"Label {obj.id}.pdf"
    )


@app.route('/requestPasswordReset', methods=['GET'])
def request_password_reset():
    user_id = request.args.get('user_id', default="")

    def bad_request_redirect():
        return redirect('/login')

    try:
        user_obj = MATERIAL_APP.find_user(user_id)
    except KeyError:
        return bad_request_redirect()

    def send_verification_email(example_user_obj):
        verification_str = create_verification_hash(example_user_obj)
        with open("EmailBodies/PasswordReset.html") as file:
            body = file.read()
        for key, val in (
            ('{{user_name}}', example_user_obj.display_name),
            ('{{reset_link}}', f"https://nubuildapp.ca/updatePassword?user_id={example_user_obj.id}&verification={verification_str}"),
            ('{{sign_off_name}}', 'NuBuild')
        ):
            body = body.replace(key, val)

        GRAPH_DRIVE.sendMail(
            sender="67ff38da-105d-4b62-908b-bfacee5335ac",
            subject="NuBuild App Password Reset",
            body=body,
            recipients=[example_user_obj.email]
        )

    send_verification_email(example_user_obj=user_obj)
    return render_template(
        "PasswordResetRequestPage.html"
    )


@app.route('/updatePassword', methods=['GET', 'POST'])
def update_password():
    vhash = request.args.get('verification', default="")
    target_user_id = request.args.get('user_id', default="")

    def bad_request_redirect():
        return redirect('/login')

    try:
        target_user_obj = MATERIAL_APP.find_user(target_user_id)
        if not isinstance(target_user_obj, User):
            return bad_request_redirect()
    except KeyError:
        return bad_request_redirect()

    if not check_verification_hash(target_user_obj, vhash):
        print("Bad request")
        return bad_request_redirect()

    if request.method == 'GET':
        if target_user_obj is not None:
            return render_template(
                "UpdatePassword.html",
                email=target_user_obj.email,
                vhash=vhash
            )
        else:
            return bad_request_redirect()

    email = request.form.get('email')
    password = request.form.get('password')
    verification = request.form.get('verification')

    if not check_verification_hash(target_user_obj, verification):
        return bad_request_redirect()

    if None in (email, password):
        return render_template(
            "UpdatePassword.html",
            email=target_user_obj.email,
            vhash=vhash
        )

    user_obj = MATERIAL_APP.find_user(email=email)
    user_obj.password = user_obj.hash_password(password)

    return redirect("/login")


@app.route('/register', methods=['GET', 'POST'])
def register():
    if request.method == 'GET':
        return render_template(
            "RegisterUser.html"
        )

    email = request.form.get('email')
    password = request.form.get('password')
    first_name = request.form.get('firstName')
    last_name = request.form.get('lastName')
    if None in (email, password, first_name, last_name):
        print(f"error registering {(email, password, first_name, last_name)}")
        return redirect("/register")

    try:
        ret = MATERIAL_APP.create_user(
            email=email,
            password=password,
            first_name=first_name,
            last_name=last_name
        )
    except KeyError:
        return redirect('/login')

    user = user_loader(email)
    flask_login.login_user(user)
    USERS[ret.id] = user

    MATERIAL_APP.async_save()

    print(f"User Made: {first_name}")

    return redirect("/")


@app.route('/login', methods=['GET'])
def login():
    next_url = request.args.get('next', default="")
    if flask_login.current_user.is_authenticated:
        if next_url:
            return redirect(next_url)
        return redirect("site?site_id=OLT1")
    print("Trying sincerely to log in.")
    print(f"Path: {template_dir}")
    return render_template(
        "Login.html",
        password_reset_link="/requestPasswordReset"
    )


@app.route('/loginAsUser', methods=['GET'])
@permission_required(['login_as_other'])
def login_as_other():
    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    target_id = request.args.get('target_id', default="")

    target_obj = MATERIAL_APP.find_user(target_id)

    if target_obj is not None:
        email = target_obj.email
        user = user_loader(email)
        user_obj = MATERIAL_APP.find_user(email)
        flask_login.login_user(user)
        USERS[user_obj.id] = user
        return redirect('/')

    possible_users = [{'id': i.id, 'text': i.email} for _, i in MATERIAL_APP.users.items()]

    return render_template(
        "LoginAsOtherUserPage.html",
        possible_users=possible_users,
        user_obj=user_obj,
        current_tab="Login as User",
        header_options=list_header_options(user_obj.id)
    )


@app.route('/logout', methods=['GET', 'POST'])
def logout():
    flask_login.logout_user()
    return redirect('/login')


@app.route('/barcode', methods=['GET'])
def barcode_test():
    return render_template(
        "BarCodeScannerTest.html"
    )


@app.route('/uploadFile', methods=['GET'])
def upload_file_url():
    parent_id = request.args.get('parent_id', default="")
    redirect_path = request.args.get('redirect', default="")
    if not redirect_path:
        redirect_path = "/"
    print(f"Parent ID: {parent_id}")
    print(f"Redirect Path: {redirect_path}")
    return render_template(
        "UploadFileTemplate.html",
        file_parent_id=parent_id,
        redirect_url=redirect_path
    )


@app.route('/uploadFile', methods=['POST'])
def upload_file_post():
    parent_id = request.form.get("parent_id")
    redirect_url = request.form.get("redirect_url")
    file = request.files['uploaded_file']
    full_file_name = secure_filename(file.filename)
    file_name, file_extension = os.path.splitext(full_file_name)
    extension_type = file.content_type

    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
        user_id = user_obj.id
    except AttributeError:
        user_id = None

    parent_id = MATERIAL_APP.lookup(parent_id).id

    temp_file_path = os.path.join(app.config['UPLOAD_FOLDER'], "TempFile")
    file.save(temp_file_path)
    GRAPH_DRIVE.settings.refresh()
    GRAPH_DRIVE.drive = 'b!gDjZv2olxk67VLnWtUOPhK5zcmZo5-xHtKJFEcgOBkTJmS8wbP28Q7Igu0QUL2EP'
    ret = GRAPH_DRIVE.upload(
        pref="01ZWWTLPKXPASKY3Q3SJFZM3WO4XSTHDPH",
        name=full_file_name,
        path=temp_file_path
    )
    onedrive_file_id = ret['id']
    GRAPH_DRIVE.settings.revert()

    source = {
        "type": "onedrive",
        "drive": 'gDjZv2olxk67VLnWtUOPhK5zcmZo5-xHtKJFEcgOBkTJmS8wbP28Q7Igu0QUL2EP',
        "item_id": onedrive_file_id
    }

    file = MATERIAL_APP.create_file(
        parent_id=parent_id,
        file_name=file_name,
        extension=file_extension,
        extension_type=extension_type,
        source=source,
        user_id=user_id
    )

    if redirect_url is None:
        redirect(f"/?obj={file.id}")

    return redirect(redirect_url)


@app.route('/api/site', methods=['GET', 'POST', 'PATCH'])
@permission_required(['edit_site', 'edit_all'])
def api_site():
    # get
    # return site json

    # post
    # create site, return json

    # patch
    # adjust specific site obj attributes
    # allow to note whether appending to a list or popping when relevant.
    # assume that if append/pop is not provided, that we are adding.
    if request.method == 'GET':
        # return a site
        raise NotImplementedError()
    if request.method == 'POST':
        # create a site
        data = request.get_json()
        site_id = data.get('site_id')
        site_type = data.get('site_type')

        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

        existing_site_obj = MATERIAL_APP.find_site(site_id)
        if existing_site_obj is not None:
            return jsonify({
                "error": f"Site {site_id} already exists."
            }), 409

        ret = MATERIAL_APP.create_site(site_id=site_id, site_type=site_type, user_id=user_obj.id)

        if isinstance(ret, Site):
            return jsonify({
                "error": "Error when creating site."
            }), 409

        return jsonify({
            "message": "Site created successfully.",
            "data": {"id": ret.id}
        }), 201
    if request.method == 'PATCH':
        # update a site
        data = request.get_json()
        site_id = data.get('site_id')
        site_obj = MATERIAL_APP.find_site(site_id)

        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

        if site_obj is None:
            return jsonify({
                "error": f"Site {site_id} was not found."
            }), 404

        # site_type = data.get('site_type')
        # status = data.get('status')
        # address = data.get('address')
        # ret = {"message": f"Site updated successfully.", "data": {"id": site_obj.id}}
        raise NotImplementedError()

    return NotImplementedError()


@app.route('/api/catalogueItems', methods=['GET'])
@permission_required(['read_catalogue_item', 'edit_all'])
def api_items():
    # get
    # return user json

    # post
    # create user, return json

    # patch
    # adjust specific user obj attributes
    # allow to note whether appending to a list or popping when relevant.
    # assume that if append/pop is not provided, that we are adding.
    ret = {'data': {}}
    for item_id, item in MATERIAL_APP.items.items():
        ret['data'][item_id] = item.json()

    print(len(ret['data']))

    return jsonify({
        "message": "Catalogue item list retrieved successfully.",
        "data": ret
    }), 200


@app.route('/api/catalogueItem', methods=['GET', 'POST', 'PATCH'])
@permission_required(['edit_catalogue_item', 'edit_all'])
def api_catalogue_item():
    # get
    # return item json

    # post
    # create item, return json

    # patch
    # adjust specific item obj attributes
    # allow to note whether appending to a list or popping when relevant.
    # assume that if append/pop is not provided, that we are adding.

    data = request.get_json()
    if request.method == 'GET':
        item_id = data.get('item_id')
        item_obj = MATERIAL_APP.lookup(item_id)
        if item_obj is None:
            return jsonify({
                "error": f"Item \"{item_id}\" not found."
            }), 404
        return jsonify({
            "message": f"Item {item_obj.item_id} found.",
            "data": item_obj.json()
        }), 200
    if request.method == 'POST':
        pass
    if request.method == 'PATCH':
        pass

    return jsonify({
        "error": "Requested feature is not implemented."
    }), 501


@app.route('/api/receiveMaterial', methods=['POST'])
@permission_required(['edit_material', 'edit_all'])
def api_receive_material():
    data = request.get_json()

    location = data.get('location')
    project = data.get('project')
    item = data.get('item')
    qty = data.get('qty')
    unique_id = data.get('unique_id')

    location_obj = MATERIAL_APP.find_site(location)
    project_obj = MATERIAL_APP.find_site(project)
    item_obj = MATERIAL_APP.find_item(item)

    print(f"Finding existing item: {item} : {item_obj}")

    if item_obj.tracked and not unique_id:
        return jsonify({
            "error": "This is a tracked item, a unique identifier is required.",
            "error_code": 2
        }), 404

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if location is None or location_obj is None:
        return jsonify({
            "error": f"Location \"{location}\" not found."
        }), 404
    if project and project_obj is None:
        return jsonify({
            "error": f"Project \"{project}\" not found."
        }), 404
    if item is None or (not item):
        return jsonify({
            "error": "No item provided."
        }), 404
    if item_obj is None:
        return jsonify({
            "error": f"Item \"{item}\" not found."
        }), 404
    if qty is None:
        return jsonify({
            "error": "Qty not provided."
        }), 400

    if project_obj is None:
        project_id = None
    else:
        project_id = project_obj.id

    ret = MATERIAL_APP.receive(
        user_id=user_obj.id,
        project_id=project_id,
        location=location_obj.id,
        qty=qty,
        item_id=item_obj.id,
        unique_id=unique_id
    )

    return jsonify({
        "message": "Item received created successfully.",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/setSiteParent', methods=['POST'])
@permission_required(['edit_site', 'edit_all'])
def api_set_site_parent():
    data = request.get_json()

    site_id = data.get('site_id')
    parent_site_id = data.get('parent_site_id')

    site_obj = MATERIAL_APP.find_site(site_id)
    parent_site_obj = MATERIAL_APP.find_site(parent_site_id)

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": "User not found."
        }), 404
    if site_obj is None:
        return jsonify({
            "error": f"Site {site_id} not found."
        }), 404
    if parent_site_obj is None:
        return jsonify({
            "error": f"Site {parent_site_id} not found."
        }), 404

    ret = MATERIAL_APP.set_site_parent(user_obj.id, site_obj.id, parent_site_obj.id)

    return jsonify({
        "message": f"Site {site_obj.site_id}'s parent set to {parent_site_obj.site_id}.",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/setMaterialParent', methods=['POST'])
@permission_required(['edit_material', 'set_material_parent', 'edit_all'])
def api_set_material_parent():
    data = request.get_json()

    material_id = data.get('material_id')
    parent_site_id = data.get('parent_site_id')

    material_obj = MATERIAL_APP.lookup(material_id)
    parent_site_obj = MATERIAL_APP.find_site(parent_site_id)

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": "User not found."
        }), 404
    if material_obj is None:
        return jsonify({
            "error": f"Material {material_id} not found."
        }), 404
    if parent_site_obj is None:
        return jsonify({
            "error": f"Site {parent_site_id} not found."
        }), 404

    ret = MATERIAL_APP.set_material_parent(
        user_id=user_obj.id,
        material_id=material_obj.id,
        parent_site_id=parent_site_obj.id
    )

    return jsonify({
        "message": f"Material {material_obj.display_name}'s parent set to {parent_site_obj.site_id}.",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/transferMaterial', methods=['POST'])
@permission_required(['edit_material', 'edit_all'])
def api_transfer_material():
    data = request.get_json()

    source = data.get('source')
    target = data.get('target')
    item = data.get('item')
    qty = data.get('qty')

    print(source, target, item, qty)

    source_obj = MATERIAL_APP.find_site(source)
    target_obj = MATERIAL_APP.find_site(target)
    item_obj = MATERIAL_APP.find_item(item)

    print([i.display_name for i in [source_obj, target_obj, item_obj]])

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if source is None or source_obj is None:
        return jsonify({
            "error": f"Source site \"{source}\" not found."
        }), 404
    if target is not None and target_obj is None:
        return jsonify({
            "error": f"Project \"{target}\" not found."
        }), 404
    if item is None or (not item):
        return jsonify({
            "error": "No item provided."
        }), 404
    if item_obj is None:
        return jsonify({
            "error": f"Item \"{item}\" not found."
        }), 404
    if qty is None:
        return jsonify({
            "error": "Qty not provided."
        }), 400

    ret = MATERIAL_APP.transfer_material(
        user_id=user_obj.id,
        target_id=target_obj.id,
        source_id=source_obj.id,
        qty=qty,
        item_id=item_obj.id
    )

    return jsonify({
        "message": "Item received created successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/dispenseMaterial', methods=['POST'])
@permission_required(['edit_material', 'edit_all'])
def api_dispense_material():
    data = request.get_json()

    source = data.get('source')
    recipient = data.get('recipient')
    project = data.get('project')
    material = data.get('material')
    qty = data.get('qty')

    print(f"source: {source}, material: {material}")

    source_obj = MATERIAL_APP.find_site(source)
    recipient_obj = MATERIAL_APP.find_user(recipient)
    project_obj = MATERIAL_APP.find_project(project)
    material_obj = MATERIAL_APP.lookup(material)

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if source is None or source_obj is None:
        return jsonify({
            "error": f"Source site \"{source}\" not found."
        }), 404
    if project is not None and project_obj is None:
        return jsonify({
            "error": f"Project \"{project}\" not found."
        }), 404
    if recipient is not None and recipient_obj is None:
        return jsonify({
            "error": f"User \"{recipient}\" not found."
        }), 404
    if material is None:
        return jsonify({
            "error": "No material provided."
        }), 400
    if material_obj is None:
        return jsonify({
            "error": f"Material \"{material}\" not found."
        }), 404
    if not isinstance(material_obj, Material):
        return jsonify({
            "error": f"Object \"{material}\" is not a material object."
        }), 406
    if qty is None:
        return jsonify({
            "error": "Qty not provided."
        }), 400
    if not material_obj.unique_id and qty is None:
        return jsonify({
            "error": "Qty not provided."
        }), 400

    mat_allocation_ret = MATERIAL_APP.dispense_material(
        user_id=user_obj.id,
        source=source_obj.id,
        recipient=recipient_obj.id,
        project=project_obj.id,
        material=material_obj.id,
        qty=qty
    )

    return jsonify({
        "message": "Item dispensed successfully!",
        "data": {"id": mat_allocation_ret.id}
    }), 200


@app.route('/api/setInventory', methods=['POST'])
@permission_required(['edit_material', 'perform_inventory', 'edit_all'])
def api_set_inventory():
    data = request.get_json()
    site_id = data.get('site_id')
    item = data.get('item')
    material_id = data.get('material')
    qty = data.get('qty')

    site_obj = MATERIAL_APP.find_site(site_id)
    item_obj = MATERIAL_APP.find_item(item)
    material_obj = MATERIAL_APP.lookup(material_id)

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if site_obj is None:
        return jsonify({
            "error": f"Site \"{site_id}\" not found."
        }), 404
    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404
    if material_obj is None and item_obj is None:
        return jsonify({
            "error": f"Material \"{material_id}\" not found."
        }), 404
    if not isinstance(material_obj, Material):
        return jsonify({
            "error": f"ID provided, \"{material_id}\" is not a material object."
        }), 404
    if item_obj is None and material_obj is None:
        return jsonify({
            "error": f"Item \"{item}\" not found."
        }), 404

    if item_obj is None:
        item_id = None
    else:
        item_id = item_obj.id

    if material_obj is None:
        material_id = None
    else:
        material_id = material_obj.id

    ret = MATERIAL_APP.set_inventory(
        user_id=user_obj.id,
        site_id=site_obj.id,
        mat_id=material_id,
        qty=qty,
        item_id=item_id
    )

    return jsonify({
        "message": "Material QOH updated successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/createSite', methods=['POST'])
@permission_required(['edit_site', 'edit_all'])
def api_create_site():
    data = request.get_json()
    site_name = data.get('site_name')
    shorthand = data.get('shorthand')
    site_type = data.get('site_type')
    parent_site_name = data.get('parent_site_name')

    parent_site_obj = MATERIAL_APP.find_site(parent_site_name)

    try:
        parent_site_id = parent_site_obj.id
    except AttributeError:
        parent_site_id = None

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    ret = MATERIAL_APP.create_site(
        site_id=site_name,
        site_type=site_type,
        user_id=user_obj.id,
        parent_site_ids=[parent_site_id],
        shorthand=shorthand
    )

    return jsonify({
        "message": "Site created successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/createRole', methods=['POST'])
@permission_required(['edit_role', 'edit_all'])
def api_create_role():
    data = request.get_json()
    site_name = data.get('role_name')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    ret = MATERIAL_APP.create_role(
        name=site_name,
        user_id=user_obj.id
    )

    print(ret)

    return jsonify({
        "message": "Role created successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/addPermission', methods=['PATCH'])
@permission_required(['edit_permission', 'edit_all'])
def api_add_permission():
    data = request.get_json()
    role_id = data.get('role_id')
    permission_title = data.get('permission')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    ret = MATERIAL_APP.add_role_permission(
        role_id=role_id,
        permission=permission_title,
        user_id=user_obj.id
    )

    print(ret)

    return jsonify({
        "message": "Role permission added successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/addUserRole', methods=['PATCH'])
@permission_required(['assign_role', 'edit_all'])
def api_add_role():
    data = request.get_json()
    role_id = data.get('role_id')
    target_user_id = data.get('target_user_id')

    role_obj = MATERIAL_APP.find_role(role_id)

    if role_obj is None:
        return jsonify({
            "error": f"Role \"{role_id}\" not found."
        }), 404

    target_user_obj = MATERIAL_APP.find_user(target_user_id)
    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{flask_login.current_user.id}\" not found."
        }), 404

    ret = MATERIAL_APP.add_user_role(
        role_id=role_obj.id,
        target_user_id=target_user_obj.id,
        user_id=user_obj.id
    )

    return jsonify({
        "message": "Role added successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/removeUserRole', methods=['PATCH'])
@permission_required(['assign_role', 'edit_all'])
def api_remove_role():
    data = request.get_json()
    role_id = data.get('role_id')
    target_user_id = data.get('target_user_id')

    role_obj = MATERIAL_APP.find_role(role_id)

    if role_obj is None:
        return jsonify({
            "error": f"Role \"{role_id}\" not found."
        }), 404

    target_user_obj = MATERIAL_APP.find_user(target_user_id)
    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{flask_login.current_user.id}\" not found."
        }), 404

    ret = MATERIAL_APP.remove_user_role(
        role_id=role_obj.id,
        target_user_id=target_user_obj.id,
        user_id=user_obj.id
    )

    return jsonify({
        "message": "Role removed successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/removePermission', methods=['PATCH'])
@permission_required(['edit_permission', 'edit_all'])
def remove_add_permission():
    data = request.get_json()
    role_id = data.get('role_id')
    permission_title = data.get('permission')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    ret = MATERIAL_APP.remove_role_permission(
        role_id=role_id,
        permission=permission_title,
        user_id=user_obj.id
    )

    return jsonify({
        "message": "Role permission added successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/createCatalogueItem', methods=['POST'])
@permission_required(['create_catalogue_item', 'edit_catalogue_item', 'edit_all'])
def api_create_catalogue_item():
    data = request.get_json()
    item_type = data.get('item_type')
    supplier = data.get('supplier')
    provided_item_id = data.get('item_id')
    mpn = data.get('mpn')
    description = data.get('description')
    shorthand = data.get('shorthand')
    tracked = data.get('tracked')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    existing_item = MATERIAL_APP.find_item(provided_item_id)
    if existing_item is not None:
        return jsonify({
            "error": f"Item {existing_item.display_name} already exists."
        }), 409

    ret = MATERIAL_APP.create_item(
        item_id=provided_item_id,
        mpn=mpn,
        description=description,
        shorthand=shorthand,
        item_type=item_type,
        supplier=supplier,
        user=user_obj.id,
        tracked=tracked
    )

    return jsonify({
        "message": "Item created successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/createComment', methods=['POST'])
@permission_required(['create_comment', 'edit_all'])
def api_create_comment():
    data = request.get_json()
    parent_id = data.get('parent_id')
    text = data.get('text')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    parent_obj = MATERIAL_APP.lookup(parent_id)

    if user_obj is None:
        return jsonify({
            "error": f"Parent object \"{parent_id}\" not found."
        }), 404

    ret = MATERIAL_APP.create_comment(
        text=text,
        parent_id=parent_obj.id,
        user_id=user_obj.id
    )

    return jsonify({
        "message": "Comment created successfully!",
        "data": {"id": ret.id, "text": text, "parent_id": parent_obj.id}
    }), 200


@app.route('/api/editCatalogueItem', methods=['PATCH'])
@permission_required(['edit_catalogue_item', 'edit_all'])
def api_edit_catalogue_item():
    data = request.get_json()
    item_id = data.get('item_id')
    item_type = data.get('item_type')
    supplier = data.get('supplier')
    provided_item_id = data.get('provided_item_id')
    mpn = data.get('mpn')
    description = data.get('description')
    shorthand = data.get('shorthand')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    existing_item = MATERIAL_APP.find_item(item_id)
    if existing_item is None:
        return jsonify({
            "error": f"Item {provided_item_id} could not be found."
        }), 404

    data = {}
    for key, new_value, old_value in (
            ('item_type', item_type, existing_item.item_type),
            ('supplier', supplier, existing_item.supplier),
            ('item_id', provided_item_id, existing_item.item_id),
            ('mpn', mpn, existing_item.mpn),
            ('description', description, existing_item.description),
            ('shorthand', shorthand, existing_item.shorthand),
    ):
        if not new_value:
            continue
        if new_value == old_value:
            print(f"{key}: {new_value} == {old_value}")
            continue
        data[key] = new_value

    if not data:
        return jsonify({
            "error": f"No values were changed."
        }), 422

    ret = MATERIAL_APP.patch_item(
        item_id=item_id,
        user_id=user_obj.id,
        data=data
    )

    return jsonify({
        "message": "Item created successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/editTimeEntry', methods=['PATCH'])
@permission_required(['edit_time_entry', 'edit_all'])
def api_edit_time_entry():
    data = request.get_json()
    time_entry_id = data.get('time_entry_id')
    project_name = data.get('project_id')
    target_name = data.get('target_id')
    work_start = data.get('work_start')
    work_end = data.get('work_end')
    notes = data.get('notes')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    existing_time_entry = MATERIAL_APP.lookup(time_entry_id)
    if existing_time_entry is None or not isinstance(existing_time_entry, TimeEntry):
        return jsonify({
            "error": f"Item {time_entry_id} could not be found."
        }), 404

    project_obj = MATERIAL_APP.find_project(project_name)
    if project_obj is not None:
        project_id = project_obj.id
    else:
        project_id = None

    target_user_obj = MATERIAL_APP.find_user(target_name)
    if target_user_obj is not None:
        target_user_id = target_user_obj.id
    else:
        target_user_id = None

    data = {}
    for key, new_value, old_value in (
            ('project', project_id, existing_time_entry.project),
            ('target', target_user_id, existing_time_entry.target),
            ('work_start', work_start, existing_time_entry.work_start),
            ('work_end', work_end, existing_time_entry.work_end),
            ('notes', notes, existing_time_entry.notes),
    ):
        if not new_value:
            continue
        if new_value == old_value:
            continue
        print(f"Updating {key} from \"{old_value}\" to \"{new_value}\"")
        data[key] = new_value

    if not data:
        return jsonify({
            "error": f"No values were changed."
        }), 422

    ret = MATERIAL_APP.patch_time_entry(
        time_entry_id=time_entry_id,
        user_id=user_obj.id,
        data=data
    )

    return jsonify({
        "message": "Time entry updated successfully!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/finalizeTimeEntry', methods=['PATCH'])
@permission_required(['edit_time_entry', 'edit_all'])
def api_finalize_time_entry():

    data = request.get_json()
    time_entry_id = data.get('time_entry_id')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if user_obj is None:
        return jsonify({
            "error": f"User \"{user_obj}\" not found."
        }), 404

    try:
        time_entry_obj = MATERIAL_APP.lookup(time_entry_id)
    except KeyError:
        return jsonify({
            "error": f"Time Entry \"{time_entry_id}\" not found."
        }), 404

    if not isinstance(time_entry_obj, TimeEntry):
        return jsonify({
            "error": f"Object found is not a TimeEntry, it is a \"{type(time_entry_obj)}\"."
        }), 400

    if time_entry_obj.status == 'Submitted':
        return jsonify({
            "error": f"Time Entry is already submitted."
        }), 400

    data = {
        'status': 'Submitted'
    }

    # create a time entry in SiteTracker
    # SITETRACKER_EXPLORER.create_record()
    project_st_id = MATERIAL_APP.lookup(time_entry_obj.project).st_id

    try:
        target_obj = MATERIAL_APP.lookup(time_entry_obj.target)
    except KeyError:
        return jsonify({
            "error": f"Couldn't find targeted user."
        }), 404
    try:
        sitetracker_resource = find_user_sitetracker_record(target_obj)
    except KeyError as e:
        return jsonify({
            "error": f"Too many matches found. {e}"
        }), 404
    resource_st_id = sitetracker_resource['Id']

    time_start = time_entry_obj.work_start
    time_end = time_entry_obj.work_end
    SITETRACKER_EXPLORER.create_time_entry(
        project_id=project_st_id,
        resource_id=resource_st_id,
        work_start=time_start,
        work_end=time_end
    )

    ret = MATERIAL_APP.patch_time_entry(
        time_entry_id=time_entry_id,
        user_id=user_obj.id,
        data=data
    )

    return jsonify({
        "message": "Time entry submitted!",
        "data": {"id": ret.id}
    }), 200


@app.route('/api/submitWorkLog', methods=['PATCH'])
@permission_required(['edit_work_log', 'edit_all', 'submit_work_log', 'edit_test'])
def api_submit_work_log():
    data = request.get_json()
    project_id = data.get('project_id')
    service_id = data.get('service_id')
    qty = data.get('qty')
    comments = data.get('comments')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    resource_id = find_user_sitetracker_record(user_obj)['Id']

    try:
        ret = SITETRACKER_EXPLORER.create_work_log(
            project_id=project_id,
            resource_id=resource_id,
            service_id=service_id,
            qty=qty,
            comments=comments
        )
    except Exception as e:
        return jsonify({
            "message": "Work log entry unable to be created.",
            "data": {"id": None, "response": str(e)}
        }), 400

    return jsonify({
        "message": "Work log submitted!",
        "data": {}
    }), 200


@app.route('/api/inventoryReport', methods=['GET'])
@permission_required(['read_all', 'edit_all'])
def api_inventory_report():
    # allow tags so we can filter material
    pass


@app.route('/api/pickUpMaterial', methods=['POST'])
def api_pick_up_material():
    data = request.get_json()
    site_id = data.get('site_id')

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    try:
        ret = MATERIAL_APP.patch_site(
            user_id=user_obj.id,
            site_id=site_id,
            data={'status': 'in_transit'}
        )
    except AttributeError:
        return jsonify({
            "error": f"Value is unchanged in {site_id}."
        }), 422
    except PermissionError:
        return jsonify({
            "error": f"Invalid attribute requested for {site_id}."
        }), 403

    if isinstance(ret, Site):
        return jsonify({
            "message": "Material QOH updated successfully!",
            "data": {"id": ret.id}
        }), 200
    return jsonify({
        "error": f"Unable to edit site {site_id}."
    }), 404


@app.route('/api/completeIntermediateTransfer', methods=['POST'])
def api_complete_intermediate_material():
    data = request.get_json()
    source_id = data.get('source_id')

    source_obj = MATERIAL_APP.find_site(source_id)

    if source_obj.status == 'delivered':
        return jsonify({
            "error": f"No destination site found for {source_id}."
        }), 404

    try:
        target_id = MATERIAL_APP.find_site(source_obj.destination_site).id
    except AttributeError:
        return jsonify({
            "error": f"No destination site found for {source_id}."
        }), 404

    user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    MATERIAL_APP.transfer_all_material(
        user_id=user_obj.id,
        source_id=source_obj.id,
        target_id=target_id
    )

    MATERIAL_APP.patch_site(
        user_id=user_obj.id,
        site_id=source_obj.id,
        data={'status': 'delivered'}
    )

    return jsonify({
        "data": {'id': target_id}
    }), 200


@app.route('/api/login', methods=['POST'])
def api_login():
    """

    :return:
    """
    data = request.get_json()
    email = data.get('email')
    password = data.get('password')

    if email is None:
        return jsonify({
            "error": "No email provided."
        }), 400
    if password is None:
        return jsonify({
            "error": "No password provided."
        }), 400

    user = user_loader(email)
    if user is None:
        return jsonify({
            "error": "Client user creation failed. Please make sure user exists"
        }), 424

    user_obj = MATERIAL_APP.find_user(email)

    # need to check password
    if not user_obj.check_password(password):
        return jsonify({
            "error": "Incorrect password."
        }), 403

    flask_login.login_user(user)
    USERS[user_obj.id] = user
    # if not next_url:
    #     return redirect("sites")
    # return redirect(next_url)
    return jsonify({
        "data": {'id': user_obj.id}
    }), 200


@app.route('/api/galaEntryUpdate', methods=['PATCH'])
# @permission_required(['edit_gala'])
def api_gala_entry_update():

    data = request.get_json()
    submission_id = data.get('submission_id')
    patch_data = data.get('data')

    # user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    #
    # if user_obj is None:
    #     return jsonify({
    #         "error": f"User \"{user_obj}\" not found."
    #     }), 404


    # download_gala_data()
    # gala_submissions = load_gala_data()
    gala_submissions = smart_load_submissions()

    submission_dict = None
    for _, submissions in gala_submissions.items():
        for name, submission in submissions.items():
            if submission['submission_id'] != submission_id:
                continue
            submission_dict = submission
            break

    if submission_dict is None:
        return jsonify({
            "error": f"Submission \"{submission_id}\" not found."
        }), 404

    for key, val in patch_data.items():
        submission_dict[key] = val

    async_upload_gala_data(gala_submissions)

    return jsonify({
        "message": "Entry updated!",
        "data": submission_dict
    }), 200


@app.route('/api/dbBackup', methods=['GET'])
def api_db_backup():
    path = MATERIAL_APP.make_backup()
    # print(path)
    # save_name = path[:path.find('.zip')]
    return send_file(
        path,
        as_attachment=True,
        download_name=path,
    )


@app.route('/api/setMaintenanceMode', methods=['POST'])
@permission_required(['set_maintenance'])
def api_set_maintenance_mode():
    """Sets entire app into Maintenance Mode.

    Restricts access to all endpoints except those pertaining to maintenance setting.
    Specifically to allow backups to have the most up to date data, and to make sure changes aren't made
    while the system is restarting.
    """
    data = request.get_json()
    state = data.get('state')
    # user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)

    if state:
        os.environ['MAINTENANCE_MODE'] = '1'
    else:
        os.environ['MAINTENANCE_MODE'] = '0'

    return jsonify({
        "message": f"Maintenance mode set to {state}",
        "data": {'state': state}
    }), 200


@app.route('/downloads/rustdesk', methods=['GET'])
def download_rustdesk():
    url = 'https://github.com/rustdesk/rustdesk/releases/download/1.4.4/rustdesk-1.4.4-x86_64.msi'
    return redirect(url)


@app.route('/downloads/bitdefender', methods=['GET'])
def download_bitdefender():
    url = 'https://cloud.gravityzone.bitdefender.com/Packages/BSTWIN/0/setupdownloader_[aHR0cHM6Ly9jbG91ZC1lY3MuZ3Jhdml0eXpvbmUuYml0ZGVmZW5kZXIuY29tL1BhY2thZ2VzL0JTVFdJTi8wL2k4ckVuVy9pbnN0YWxsZXIueG1sP2xhbmc9ZW4tVVM=].exe'
    return redirect(url)


@app.route('/downloads/rmm', methods=['GET'])
def download_rmm():
    url = 'https://shared.outlook.inky.com/link?domain=ca.ninjarmm.com&t=h.eJxtj7tywyAQRX_Fozq8BBhw5SRVitjfsIZFJkbII9CkyOTfYzIp0949e-ber2Fb83DYDdfW7vXAmAdaUvmAdZ6pX2YGE5bGUqkNcsaVjWHUXFtJxmgEUU4E4gxwYoWwKpoYESITnHKqjLDs1F3nguS5e8hpe9lSDq9LaSv4lsr0Vjx5h1TOMSb_wLa20Lmm4Wk33Hqvsl36B5sqwies4fgXpOKpBybNRXOBTkqn9jLspYuPSKB2KDQGYMJoJ-w4WtULcSW6GX8XY74HrLejnxr6a1nyMiWsfXVnQmf-OX3_AKBlYQc.MEQCIFpgCRxHezk9Uz4zOBqqtGPSiD9IxP0bwuuDmvF9pt6XAiB7uCDoXTmqYrHXzfodbv0ugwFBSwO1hFOQ9Y7LIHCfBg'
    return redirect(url)


@app.route('/downloads/params', methods=['GET'])
@permission_required(['download_all'])
def download_params():
    return send_file('Parameters.json')


@app.route('/gala/register', methods=['GET', 'POST'])
def gala_register():
    # https://form.jotform.com/262393865563065?displayType=nubuild&tableNumber=Brass
    # Jotform sends data as multipart/form-data or application/x-www-form-urlencoded
    download_gala_data()
    truth_dict = load_gala_data()
    form_data = request.form.to_dict()
    print(form_data)
    try:
        table = form_data['tablenumber']
    except KeyError:
        table = 'tableless'
    try:
        name = f"{form_data['name[first]']} {form_data['name[last]']}"
        submission_id = form_data['submission_id']
    except KeyError:
        return "I am sorry but there is a problem with your submission. Please feel free to resubmit. If you made a payment, please reach out to gseaward@nubuildinc.ca to resolve this issue."
    try:
        plus_one_name = f"{form_data['nameof[first]']} {form_data['nameof[last]']}"
    except KeyError:
        plus_one_name = None
    try:
        email = form_data['email']
    except KeyError:
        email = None
    try:
        has_plus_one = form_data['wouldYou'] == 'Yes please!'
    except KeyError:
        has_plus_one = False

    package = {
        'table': table,
        'name': name,
        'email': email,
        'plus_one_name': plus_one_name,
        'has_plus_one': has_plus_one,
        'paid': False,
        'submission_id': submission_id
    }

    if table not in truth_dict:
        truth_dict[table] = {}

    if table.lower() not in ['nubuild', 'individual', 'tableless'] and len(truth_dict[table]) >= 10:
        return "I am sorry but this table has already been fully booked!"

    truth_dict[table][name] = package

    ret = upload_gala_data(truth_dict)

    # with open(f"{GALA_SAVE_NAME}", 'w') as file:
    #     json.dump(truth_dict, file, indent=2)
    #
    # ret = GRAPH_DRIVE.upload(
    #     pref='01ZWWTLPLOUELMUI5ETRHZCJROLL2W2OU4',
    #     name=GALA_SAVE_NAME,
    #     path=f"{GALA_SAVE_NAME}"
    # )

    # send confirmation email

    generate_gala_qr_code(provided_name=name, submission_id=submission_id)

    attachments = [
        {'name': 'registration_image.png', 'path': 'gala_registration_image.png'},
        {'name': 'QRCode.png', 'path': 'label.png'}
    ]

    body = '''<img src='cid:registration_image.png' alt='Company Logo'/>'''
    body = body.replace('\n', '<br>')
    GRAPH_DRIVE.sendMail(
        sender='88b94196-dabe-4d8b-b2f7-d23686f7c95c',  # Alex Russo
        subject="This is your event ticket! Please save this QR code, as it will be required for entry.",
        recipients=[email],
        body=body,
        attachments=attachments
    )

    print(f"Done! : {ret}")
    return redirect(f'/gala/entry?id={submission_id}')


@app.route('/gala/qrcode', methods=['GET'])
def gala_qr_code():
    provided_name = request.args.get('name', default="")
    fixed_name = provided_name.lower().strip()
    truth_dict = load_gala_data()
    submission_id = None
    for table_id, name_dict in truth_dict.items():
        for name, submission_data in name_dict.items():
            if name.lower().strip() != fixed_name:
                continue
            provided_name = name
            submission_id = submission_data['submission_id']
            break
    if submission_id is None:
        return "No submission found, please reach out to gseaward@nubuildinc.ca"
    generate_gala_qr_code(provided_name=provided_name, submission_id=submission_id)
    return send_file(
        'label.png',
        as_attachment=True,
        download_name=f"Gala_Access_{submission_id}.png"
    )


@app.route('/gala/entry', methods=['GET'])
def gala_entry():
    entry_id = request.args.get('id', default="")
    entry_name = None

    submission = None
    submission_status = None
    truth_dict = load_gala_data()
    for table_id, name_dict in truth_dict.items():
        for name, submission_data in name_dict.items():
            if submission_data['submission_id'] != entry_id:
                continue
            entry_name = name
            submission = submission_data
            break

    edit_permission_status = False
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
        edit_permission_status = MATERIAL_APP.check_permission(user_id=user_obj.id, permission_ids=['edit_gala'])
    except AttributeError:
        user_obj = None

    if edit_permission_status:
        return render_template(
            "GalaSignInPage.html",
            name=entry_name,
            submission=submission,
            submission_status=submission_status,
            user_obj=user_obj,
            current_tab="Gala Entry",
            header_options=list_header_options(user_obj.id)
        )
    else:
        return render_template(
            "GalaEntryPage.html",
            name=entry_name,
            current_tab="Gala Entry",
        )


@app.route('/gala/list', methods=['GET'])
@permission_required(['read_gala', 'edit_gala'])
@flask_login.login_required
def gala_list():
    download_gala_data()
    truth_dict = load_gala_data()
    # ret = []
    # for _, table_group in truth_dict.items():
    #     for _, submission in table_group.items():
    #         ret.append(submission)
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    checked_in_total = 0
    remaining_total = 0
    partially_checked_in_total = 0
    checked_out_total = 0

    columns = ('Name', 'Email', 'Plus One', 'Has a Plus One', 'Table', 'Status')
    table = AppTableData('Gala Submissions', columns=columns)
    for _, table_group in truth_dict.items():
        for _, submission in table_group.items():
            name = submission['name']
            email = submission['email']
            plus_one_name = submission['plus_one_name']
            table_name = submission['table']
            try:
                status = submission['status']
            except KeyError:
                status = 'Unknown'
            try:
                has_plus_one = submission['has_plus_one']
            except KeyError:
                has_plus_one = False

            attendees = 1
            if has_plus_one:
                attendees += 1
            total_checked_in = 0
            match status:
                case 'Checked In':
                    total_checked_in += attendees
                case 'Partially Checked In':
                    total_checked_in += 1
                    partially_checked_in_total += 1
                case 'Checked Out':
                    checked_out_total += attendees

            checked_in_total += total_checked_in
            remaining_total += attendees - total_checked_in

            row = [name, email, plus_one_name, has_plus_one, table_name, status]
            table.add_row(row, row_link=f"/gala/entry?id={submission['submission_id']}")

    return render_template(
        "GalaList.html",
        user_obj=user_obj,
        tickets=table,
        current_tab="Gala List",
        header_options=list_header_options(user_obj.id),
        checked_in_total=checked_in_total,
        remaining_total=remaining_total,
        partially_checked_in_total=partially_checked_in_total,
        checked_out_total=checked_out_total,
    )


@app.route('/test', methods=['GET'])
def test_url():
    table_data = AppTableData("Material", ['ID', 'Name', 'Shorthand', 'Qty', 'Status'], [[1, "Grady", "GY", 14, 'Paid'], [2, "Steve", "Steve-o Magui", 0, 'Unpaid']])
    mat_table_data = MaterialTableData([MATERIAL_APP.lookup(i) for i in MATERIAL_APP.material])
    return render_template(
        "TestSearchableTable.html",
        material_list=mat_table_data
    )


@app.route('/fieldHome', methods=['GET'])
@flask_login.login_required
def field_home_url():
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    try:
        sitetracker_resource = find_user_sitetracker_record(user_obj)
    except KeyError:
        return redirect(f"/user?user_id={user_obj.id}")
    sitetracker_resource_id = sitetracker_resource['Id']

    sitetracker_projects = SITETRACKER_EXPLORER.list_my_projects(
        user_resource_record_id=sitetracker_resource_id
    )

        # print(f"Some serious testing: {project}")

    for nb, project in sitetracker_projects.items():
        update_project(project)

    projects = [MATERIAL_APP.find_project(project['Id']) for nb, project in sitetracker_projects.items()]
    print(f"These are my projects: {projects}")
    print([i.nb_id if i else "" for i in projects])

    projects = sorted([i for i in projects if i], key=lambda x: x.nb_id)

    # project_objs = [{'id': project.id, 'text': project.display_name} for project in projects]
    # project_objs = sorted(project_objs, key=lambda x: x['text'])
    project_objs = list_all_projects()

    my_projects = ProjectTableData(projects)

    # get a table of the users material
    field_material_table = generate_field_material_table(user_id=user_obj.id, target_site_id=None)

    return render_template(
        "FieldHome.html",
        user_obj=user_obj,
        my_projects=my_projects,
        current_tab="Home",
        project_objs=project_objs,
        default_material_target=None,
        field_material_table=field_material_table,
        header_options=list_header_options(user_obj.id)
    )


@app.route('/fieldProject', methods=['GET'])
@flask_login.login_required
def field_project_url():
    project_id = request.args.get('project_id', default="")
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    project_obj = MATERIAL_APP.lookup(project_id)

    return render_template(
        "FieldProjectPage.html",
        user_obj=user_obj,
        project_obj=project_obj,
        current_tab="Project",
        header_options=list_header_options(user_obj.id)
    )


@app.route('/fieldTimeEntries', methods=['GET'])
@flask_login.login_required
def field_time_entries_url():
    project_id = request.args.get('project_id', default="")
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    try:
        project_obj = MATERIAL_APP.lookup(project_id)
    except KeyError:
        return redirect('/')

    time_entries = [time_entry for _, time_entry in MATERIAL_APP.time_entries.items() if time_entry.project == project_obj.id]

    time_entry_table = TimeEntryTableData(time_entries)

    return render_template(
        "FieldTimeEntries.html",
        current_tab="Time Entries",
        project_obj=project_obj,
        time_entry_table=time_entry_table,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route('/addTimeEntry', methods=['GET'])
@flask_login.login_required
def add_time_entry_url():
    project_id = request.args.get('project_id', default="")
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    project_obj = MATERIAL_APP.lookup(project_id)

    time_entry_obj = MATERIAL_APP.create_time_entry(
        project=project_obj.id,
    )

    return redirect(f"/timeEntry?entry_id={time_entry_obj.id}")


@app.route('/timeEntry', methods=['GET'])
@flask_login.login_required
def field_time_entry_url():
    time_entry_id = request.args.get('entry_id', default="")
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    time_entry_obj = MATERIAL_APP.lookup(time_entry_id)

    sitetracker_resource = find_user_sitetracker_record(user_obj)
    sitetracker_resource_id = sitetracker_resource['Id']

    my_projects = SITETRACKER_EXPLORER.list_my_projects(
        user_resource_record_id=sitetracker_resource_id
    )
    possible_projects = []
    for project_name in sorted(my_projects):
        project_obj = MATERIAL_APP.find_project(project_name)
        if project_obj is None:
            continue
        possible_projects.append({'id': project_obj.id, 'text': project_obj.display_name})

    st_targets = SITETRACKER_EXPLORER.list_possible_crew_mates(sitetracker_resource_id)
    st_targets = sorted(list(set([i['sitetracker__Resource__r']['Name'] for i in st_targets])))
    possible_targets = []
    for target_name in st_targets:
        target_obj = MATERIAL_APP.find_user(target_name)
        if target_obj is None:
            continue
        possible_targets.append({'id': target_obj.id, 'text': target_obj.display_name})

    return render_template(
        "TimeEntryPage.html",
        current_tab="Time Entry",
        user_obj=user_obj,
        possible_projects=possible_projects,
        possible_targets=possible_targets,
        time_entry_obj=time_entry_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route('/fieldWorkLogs', methods=['GET'])
@flask_login.login_required
def field_work_logs_url():
    project_id = request.args.get('project_id', default="")
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    project_obj = MATERIAL_APP.lookup(project_id)

    sitetracker_resource = find_user_sitetracker_record(user_obj)
    sitetracker_resource_id = sitetracker_resource['Id']

    allocation_records = SITETRACKER_EXPLORER.list_my_allocations(
        user_resource_record_id=sitetracker_resource_id,
        project_record_id=project_obj.st_id
    )

    item_ids = [i['sitetracker__Item__c'] for i in allocation_records]

    item_records = SITETRACKER_EXPLORER.get_item_info(item_ids)

    service_dict = {i['Id']: {'name': i['Name']} for i in item_records}

    for allocation in allocation_records:
        item_id = allocation['sitetracker__Item__c']
        try:
            service_dict[item_id]['remaining'] += allocation['sitetracker__Total_Planned_Amount__c']
        except KeyError:
            service_dict[item_id]['remaining'] = allocation['sitetracker__Total_Planned_Amount__c']
        if allocation['NB_Non_Rejected_Work_Log_Qty__c'] is not None:
            service_dict[item_id]['remaining'] -= allocation['NB_Non_Rejected_Work_Log_Qty__c']

    possible_services = sorted([{'id': key, 'text': val['name']} for key, val in service_dict.items()], key=lambda x: x['text'])

    return render_template(
        "FieldWorkLogs.html",
        project_obj=project_obj,
        service_dict=json.dumps(service_dict),
        possible_services=possible_services,
        current_tab="Log Work",
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route('/workLog', methods=['GET'])
@flask_login.login_required
def field_work_log_url():
    work_log_id = request.args.get('log_id', default="")
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    return render_template(
        "WorkLog.html",
        current_tab="Work Log",
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route('/fieldMaterial', methods=['GET'])
@flask_login.login_required
def field_material_url():
    project_id = request.args.get('project_id', default="")
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    project_obj = MATERIAL_APP.lookup(project_id)

    project_site_id = project_obj.site
    field_material_table = generate_field_material_table(user_id=user_obj.id, target_site_id=project_site_id)

    project_objs = list_all_projects()

    return render_template(
        "FieldMaterial.html",
        current_tab="Log Material",
        field_material_table=field_material_table,
        default_material_target=project_obj,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route('/fieldProjectFiles', methods=['GET'])
@flask_login.login_required
def field_project_files_url():
    project_id = request.args.get('project_id', default="")
    try:
        user_obj = MATERIAL_APP.find_user(flask_login.current_user.id)
    except AttributeError:
        user_obj = None

    project_obj = MATERIAL_APP.lookup(project_id)

    st_files = SITETRACKER_EXPLORER.list_project_files(project_obj.st_id)

    print(st_files)

    # files = [file for _, file in MATERIAL_APP.files.items()]  #  if file.parent == project_obj.id

    file_table = STFileTableData(st_files)


    return render_template(
        "ProjectFiles.html",
        current_tab="Files",
        file_table=file_table,
        user_obj=user_obj,
        header_options=list_header_options(user_obj.id)
    )


@app.route('/file', methods=['GET'])
@flask_login.login_required
def file_download_url():
    return send_file(
        'label.png',
        as_attachment=True,
        download_name="Example.png"
    )


@app.route('/stfile', methods=['GET'])
@flask_login.login_required
def st_file_download_url():
    content_document_id = request.args.get('document_id', default="")

    save_path = "st_download"

    file = SITETRACKER_EXPLORER.download_content_document(
        content_document_id=content_document_id,
        save_path=save_path
    )
    return send_file(
        save_path,
        as_attachment=True,
        download_name=file
    )


if __name__ == '__main__':
    app.run(host='0.0.0.0', port=5000)
