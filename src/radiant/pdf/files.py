from threading import Lock

import pypdfium2.raw as pdfium
from pypdfium2 import PdfDocument, PdfiumError, PdfPage

from radiant.errors import DamagedError, EncryptedError

PDFIUM = Lock()
"""pdfium 只能一个线程用, 几个一起用会读串, 还会让整个进程崩掉"""

MOST_PAGES = 100_000
"""正常的文件远远用不到, 而几个字节就能说出有一百万页"""

WRITTEN = {pdfium.FPDF_ANNOT_FREETEXT, pdfium.FPDF_ANNOT_STAMP, pdfium.FPDF_ANNOT_WIDGET}
"""写着字或者盖着图的批注"""


def open_file(data: bytes) -> PdfDocument:
    try:
        file = PdfDocument(data)
    except PdfiumError as e:
        if e.err_code == pdfium.FPDF_ERR_PASSWORD:
            raise EncryptedError("文件有密码") from e
        if e.err_code == pdfium.FPDF_ERR_SECURITY:
            raise EncryptedError("文件的加密方式不支持") from e
        raise
    if len(file) > MOST_PAGES:
        raise DamagedError("页数太多")
    file.init_forms()  # 有的表单只存了填的值, 画成什么样要现算
    return file


def open_page(file: PdfDocument, i: int) -> PdfPage:
    """批注框、印章和表单里填的字单独存着, 先画进页面里。圈圈画画的不要, 会和表格的线混在一起"""

    page = file[i]
    has_written = False
    for k in reversed(range(pdfium.FPDFPage_GetAnnotCount(page))):
        annotation = pdfium.FPDFPage_GetAnnot(page, k)
        if pdfium.FPDFAnnot_GetSubtype(annotation) in WRITTEN:
            has_written = True
        else:
            pdfium.FPDFPage_RemoveAnnot(page, k)
        pdfium.FPDFPage_CloseAnnot(annotation)
    if not has_written:
        return page

    pdfium.FPDFPage_Flatten(page, pdfium.FLAT_NORMALDISPLAY)
    page.close()
    return file[i]
