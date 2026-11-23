import openpyxl

from SiteTracker import SiteTrackerExplorer
import openpyxl


DOC_GEN_SITETRACKER = SiteTrackerExplorer()


class FileTemplate:
    def __init__(self, template_record_id=None, parent_record_id=None):
        self.parent_record_id = parent_record_id
        self.template_record_id = template_record_id
        self.path_root = f"docgen_template"
        self.is_open = False
        self.extension = 'txt'
        self.title = None
        self.object_id = None

        self.template_obj = None

        self.required_fields = None

        self._parent_field = ''
        self._fields = None

        self.template_options = {
            'xlsx': ExcelTemplate,
            'docx': WordTemplate
        }

    def get_extension_type(self):
        keys = ['Title', 'FileExtension']
        data = DOC_GEN_SITETRACKER.get_record(
            object_id='ContentDocument',
            record_id=self.template_record_id,
            keys=keys,
            exclude_defaults=True
        )
        self.extension = data['FileExtension']
        self.title = data['Title']

    @property
    def path(self):
        return f"{self.path_root}.{self.extension}"

    @property
    def default_query(self):
        return f"{self.object_id} where id = '{self.parent_record_id}'"

    def download(self):
        self.object_id = DOC_GEN_SITETRACKER.get_record_object_id(record_id=self.parent_record_id)
        self.get_extension_type()

        path = DOC_GEN_SITETRACKER.download_content_document(self.template_record_id, save_path=self.path)

        self.template_obj = self.template_options[self.extension](self.path, parent=self)

        return path

    def open_file(self):
        self.template_obj.open_file()

    def close_file(self):
        self.template_obj.close_file()

    def list_fields(self):
        self.required_fields = []

        self.template_obj.list_fields()

        return self.required_fields

    def extract_fields(self, text):
        if text is None:
            return []
        for ignore in ['\\{', '\\}']:
            text = text.replace(ignore, '')

        ret = []
        reading = False
        for i in text:
            if i == '{':
                ret.append('')
                reading = True
            elif i == '}':
                reading = False
            elif reading:
                ret[-1] += i

        return ret

    def insert_fields(self, text, field_dict, parent=None):
        pass

    def process_field(self, field):
        if field.find("LoopStart:") != -1:
            self._parent_field = field[field.find("LoopStart:")+len("LoopStart:"):]
            return
        if field.find("LoopEnd") != -1:
            self._parent_field = self.default_query
            return
        if self._parent_field not in self._fields:
            self._fields[self._parent_field] = []
        self._fields[self._parent_field].append(field)

    def reset_fields(self):
        self._parent_field = self.default_query
        self._fields = {}

    def get_field_data(self):
        if self._fields is None:
            raise ValueError("Required fields have not been determined yet.")


class ExcelTemplate:
    def __init__(self, path, parent):
        self.path = path
        self.file_obj = None
        self.parent = parent

    def open_file(self):
        self.file_obj = openpyxl.load_workbook(self.path)

    def close_file(self):
        self.file_obj.close()
        self.file_obj = None

    def list_fields(self):
        book = self.file_obj

        self.parent.reset_fields()

        for sheet in book:
            for row in sheet.iter_rows(values_only=True):
                for cell_value in row:
                    cell_fields = self.parent.extract_fields(cell_value)
                    for field in cell_fields:
                        self.parent.process_field(field)

        print(self.parent._fields)


class WordTemplate:
    def __init__(self, path, parent):
        self.path = path
        self.file_obj = None
        self.parent = parent


class SiteTrackerDocGen:
    def __init__(self):
        pass

    def generate_document(self, record_id, template_record_id, save_as_pdf=False):
        # download the template
        template = FileTemplate(template_record_id=template_record_id, parent_record_id=record_id)
        template.download()
        template.open_file()

        # list every datapoint that needs to be filled in
        # - if there is a loop, potentially prompt the user for a subset of the looped items
        fields = template.list_fields()

        # make the SiteTracker calls to get required information

        # loop over the document again, filling in the information this time

        # potentially convert the document into pdf
        # - linux has trouble with this

        return 1


if __name__ == '__main__':
    doc_gen = SiteTrackerDocGen()

    save_path = doc_gen.generate_document(
        record_id='a47OH00000MXjZZYA1',
        template_record_id='069OH00000e8QhRYAU',
        save_as_pdf=True
    )

    print(save_path)
