"""Terraform scanner rules."""
from checks.terraform_check import CONTROLS, run_terraform_compliance_check, scan_terraform_security
from tests.support import IsolatedTestCase

TAGS = 'tags = { Environment = "Test" }'


class TestTerraformCheck(IsolatedTestCase):
    def scan(self, content):
        (self.temp_dir / "main.tf").write_text(content, encoding="utf-8")
        return [finding["title"] for finding in scan_terraform_security(self.temp_dir)["findings"]]

    def security_group(self, rule):
        return self.scan(f'resource "aws_security_group" "sg" {{\n {TAGS}\n {rule}\n}}')

    def test_sample_configuration(self):
        titles = [f["title"] for f in scan_terraform_security()["findings"]]
        self.assertIn("Unrestricted Ingress to Sensitive Port 5432", titles)
        self.assertIn("S3 Bucket 'legacy_analytics_temp' Missing Server-Side Encryption Configuration", titles)
        self.assertNotIn("Unrestricted Ingress to Sensitive Port 22", titles)  # Restricted to a corporate CIDR

    def test_public_egress_is_not_ingress(self):
        self.assertEqual(self.security_group(
            'ingress { from_port = 22\n to_port = 22\n cidr_blocks = ["10.0.0.0/8"] }\n'
            'egress { from_port = 0\n to_port = 0\n cidr_blocks = ["0.0.0.0/0"] }'), [])

    def test_port_ranges_and_ipv6_are_checked(self):
        self.assertEqual(self.security_group(
            'ingress { from_port = 20\n to_port = 25\n ipv6_cidr_blocks = ["::/0"] }'),
            ["Unrestricted Ingress to Sensitive Port 22"])

    def test_all_protocols_expose_every_port(self):
        self.assertEqual(len(self.security_group(
            'ingress { from_port = 0\n to_port = 0\n protocol = "-1"\n cidr_blocks = ["0.0.0.0/0"] }')), 5)

    def test_comments_are_ignored(self):
        self.assertEqual(self.security_group(
            '# ingress { from_port = 22 to_port = 22 cidr_blocks = ["0.0.0.0/0"] }'), [])

    def test_encryption_may_be_defined_in_another_file(self):
        (self.temp_dir / "crypto.tf").write_text(
            'resource "aws_s3_bucket_server_side_encryption_configuration" "c" {\n'
            '  rule {}\n  bucket = aws_s3_bucket.data.id\n}', encoding="utf-8")
        self.assertEqual(self.scan(f'resource "aws_s3_bucket" "data" {{ {TAGS} }}'), [])

    def test_nothing_to_scan_is_not_a_pass(self):
        before = self.control("A.8.20")
        self.assertEqual(run_terraform_compliance_check(self.temp_dir)["status"], "WARNING")
        self.assertEqual(self.control("A.8.20"), before)

    def test_run_updates_controls(self):
        run_terraform_compliance_check()
        self.assertEqual({cid: self.control(cid)["status"] for cid in CONTROLS}, dict.fromkeys(CONTROLS, "WARNING"))
