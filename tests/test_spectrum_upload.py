import unittest

from api.spectrum import read_upload


class SpectrumUploadTests(unittest.TestCase):
    def test_original_tab_separated_format(self):
        self.assertEqual(read_upload(b"204\t1.5\r\n1998\t2.5\r\n", ".txt"), ([204, 1998], [1.5, 2.5]))

    def test_csv_with_header_and_decimal_commas(self):
        csv = "Déplacement Raman;Intensité\n204;1,5\n1998;2,5\n".encode("utf-8")
        self.assertEqual(read_upload(csv, ".csv"), ([204, 1998], [1.5, 2.5]))

    def test_csv_with_quoted_fields_and_utf8_bom(self):
        csv = '\ufeff"raman_shift","intensity"\n"204","1.5"\n"1998","2.5"\n'.encode("utf-8")
        self.assertEqual(read_upload(csv, ".csv"), ([204, 1998], [1.5, 2.5]))

    def test_invalid_spectra(self):
        inputs = (
            b"",
            b"204,1.5",
            b"204,1.5,3\n1998,2",
            b"204,not-a-number\n1998,2",
            b"204,NaN\n1998,2",
            b"204,1\n1998,Inf",
            b'204,"1\n1998,2',
            b"\xff\n",
        )
        for data in inputs:
            with self.subTest(data=data):
                with self.assertRaises(ValueError):
                    read_upload(data, ".csv")
