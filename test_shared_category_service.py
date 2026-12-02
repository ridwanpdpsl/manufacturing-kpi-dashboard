
import unittest

from copy import deepcopy

from shared_category_service import (
    get_machine_group,
    get_shared_reject_categories,
    get_machine_reject_categories,
    resolve_reject_id,
    get_global_loss_categories,
    get_reject_options,
    get_loss_options
)


# ==========================================
# SIMULATED MASTER DATABASE
# ==========================================

def create_test_masters():

    return {

        "machines": [

            {
                "machine_id": "CCM-03",
                "machine_group": "GRP-CCM",
                "status": "DRAFT"
            },

            {
                "machine_id": "CCM-04",
                "machine_group": "GRP-CCM",
                "status": "DRAFT"
            },

            {
                "machine_id": "P-03",
                "machine_group": "GRP-P",
                "status": "DRAFT"
            }
        ],

        "machine_groups": [

            {
                "machine_group": "GRP-CCM",
                "group_name": "CCM",
                "status": "DRAFT"
            },

            {
                "machine_group": "GRP-P",
                "group_name": "STRAW",
                "status": "DRAFT"
            }
        ],

        "reject_groups": [

            {
                "reject_group_id": "RG-CCM-01",
                "machine_group": "GRP-CCM",
                "reject_name": "Awal start",
                "status": "DRAFT"
            },

            {
                "reject_group_id": "RG-CCM-02",
                "machine_group": "GRP-CCM",
                "reject_name": "Blackspot",
                "status": "DRAFT"
            },

            {
                "reject_group_id": "RG-P-01",
                "machine_group": "GRP-P",
                "reject_name": "Extruder",
                "status": "DRAFT"
            }
        ],

        "rejects": [

            {
                "reject_id": "R017",
                "machine_id": "CCM-03",
                "reject_name": "Awal start",
                "reject_group_id": "RG-CCM-01",
                "status": "DRAFT"
            },

            {
                "reject_id": "R018",
                "machine_id": "CCM-03",
                "reject_name": "Blackspot",
                "reject_group_id": "RG-CCM-02",
                "status": "DRAFT"
            },

            {
                "reject_id": "R024",
                "machine_id": "CCM-04",
                "reject_name": "Awal start",
                "reject_group_id": "RG-CCM-01",
                "status": "DRAFT"
            },

            {
                "reject_id": "R025",
                "machine_id": "CCM-04",
                "reject_name": "Blackspot",
                "reject_group_id": "RG-CCM-02",
                "status": "DRAFT"
            },

            {
                "reject_id": "R001",
                "machine_id": "P-03",
                "reject_name": "Extruder",
                "reject_group_id": "RG-P-01",
                "status": "DRAFT"
            }
        ],

        "losses": [

            {
                "loss_id": "L010",
                "ho_category": "PLN (PEMADAMAN)",
                "source_system": "HO",
                "ho_time_class": "PLANNED",
                "status": "DRAFT"
            },

            {
                "loss_id": "L012",
                "ho_category": "PLN (MATI LAMPU)",
                "source_system": "HO",
                "ho_time_class": "UNPLANNED",
                "status": "DRAFT"
            },

            {
                "loss_id": "L016",
                "ho_category": "Other",
                "source_system": "HO",
                "ho_time_class": "UNPLANNED",
                "status": "DRAFT"
            },

            {
                "loss_id": "L001",
                "ho_category": "",
                "source_system": "SBL",
                "ho_time_class": "",
                "status": "DRAFT"
            }
        ]
    }


# ==========================================
# SHARED CATEGORY UNIT TESTS
# ==========================================

class SharedCategoryTests(unittest.TestCase):

    def setUp(self):

        self.masters = create_test_masters()


    # ======================================
    # A. MACHINE GROUP VALIDATION
    # ======================================

    def test_01_valid_machine_group(self):

        result = get_machine_group(
            self.masters,
            "CCM-03"
        )

        self.assertEqual(
            result["machine_group"],
            "GRP-CCM"
        )


    def test_02_unknown_machine(self):

        with self.assertRaises(ValueError):

            get_machine_group(
                self.masters,
                "UNKNOWN"
            )


    def test_03_missing_machine_group(self):

        self.masters["machines"][0][
            "machine_group"
        ] = "INVALID"

        with self.assertRaises(ValueError):

            get_machine_group(
                self.masters,
                "CCM-03"
            )


    def test_04_inactive_machine_group(self):

        self.masters["machine_groups"][0][
            "status"
        ] = "INACTIVE"

        with self.assertRaises(ValueError):

            get_machine_group(
                self.masters,
                "CCM-03"
            )


    def test_05_duplicate_machine_id(self):

        self.masters["machines"].append(
            deepcopy(
                self.masters["machines"][0]
            )
        )

        with self.assertRaises(ValueError):

            get_machine_group(
                self.masters,
                "CCM-03"
            )


    # ======================================
    # B. SHARED REJECT VALIDATION
    # ======================================

    def test_06_valid_shared_categories(self):

        result = get_shared_reject_categories(
            self.masters,
            "CCM-03"
        )

        self.assertEqual(len(result), 2)

        self.assertEqual(
            {
                row["reject_group_id"]
                for row in result
            },
            {
                "RG-CCM-01",
                "RG-CCM-02"
            }
        )


    def test_07_duplicate_reject_group_id(self):

        self.masters["reject_groups"].append(
            deepcopy(
                self.masters["reject_groups"][0]
            )
        )

        with self.assertRaises(ValueError):

            get_shared_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_08_duplicate_shared_name(self):

        self.masters["reject_groups"][1][
            "reject_name"
        ] = "Awal start"

        with self.assertRaises(ValueError):

            get_shared_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_09_empty_shared_name(self):

        self.masters["reject_groups"][0][
            "reject_name"
        ] = ""

        with self.assertRaises(ValueError):

            get_shared_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_10_no_shared_categories(self):

        for row in self.masters["reject_groups"]:

            if row["machine_group"] == "GRP-CCM":

                row["status"] = "INACTIVE"

        with self.assertRaises(ValueError):

            get_shared_reject_categories(
                self.masters,
                "CCM-03"
            )


    # ======================================
    # C. INDIVIDUAL REJECT MAPPING
    # ======================================

    def test_11_valid_machine_mapping(self):

        result = get_machine_reject_categories(
            self.masters,
            "CCM-03"
        )

        self.assertEqual(
            {
                row["reject_id"]
                for row in result
            },
            {"R017", "R018"}
        )

        for row in result:

            self.assertEqual(
                row["machine_id"],
                "CCM-03"
            )

            self.assertEqual(
                row["machine_group"],
                "GRP-CCM"
            )


    def test_12_duplicate_reject_id(self):

        self.masters["rejects"].append(
            deepcopy(
                self.masters["rejects"][0]
            )
        )

        with self.assertRaises(ValueError):

            get_machine_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_13_invalid_reject_group_mapping(self):

        self.masters["rejects"][0][
            "reject_group_id"
        ] = "UNKNOWN"

        with self.assertRaises(ValueError):

            get_machine_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_14_cross_group_mapping(self):

        self.masters["rejects"][0][
            "reject_group_id"
        ] = "RG-P-01"

        with self.assertRaises(ValueError):

            get_machine_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_15_reject_name_mismatch(self):

        self.masters["rejects"][0][
            "reject_name"
        ] = "Wrong name"

        with self.assertRaises(ValueError):

            get_machine_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_16_incomplete_mapping(self):

        self.masters["rejects"].pop(0)

        with self.assertRaises(ValueError):

            get_machine_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_17_duplicate_group_mapping(self):

        new_row = deepcopy(
            self.masters["rejects"][0]
        )

        new_row["reject_id"] = "R999"

        self.masters["rejects"].append(
            new_row
        )

        with self.assertRaises(ValueError):

            get_machine_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_18_inactive_reject_mapping(self):

        self.masters["rejects"][0][
            "status"
        ] = "INACTIVE"

        with self.assertRaises(ValueError):

            get_machine_reject_categories(
                self.masters,
                "CCM-03"
            )


    def test_19_empty_reject_id(self):

        self.masters["rejects"][0][
            "reject_id"
        ] = ""

        with self.assertRaises(ValueError):

            get_machine_reject_categories(
                self.masters,
                "CCM-03"
            )


    # ======================================
    # D. REJECT ID RESOLUTION
    # ======================================

    def test_20_resolve_ccm03(self):

        result = resolve_reject_id(
            self.masters,
            "CCM-03",
            "RG-CCM-01"
        )

        self.assertEqual(result, "R017")


    def test_21_resolve_ccm04(self):

        result = resolve_reject_id(
            self.masters,
            "CCM-04",
            "RG-CCM-01"
        )

        self.assertEqual(result, "R024")


    def test_22_resolve_wrong_group(self):

        with self.assertRaises(ValueError):

            resolve_reject_id(
                self.masters,
                "CCM-03",
                "RG-P-01"
            )


    # ======================================
    # E. GLOBAL LOSS VALIDATION
    # ======================================

    def test_23_valid_planned_losses(self):

        result = get_global_loss_categories(
            self.masters,
            "PLANNED"
        )

        self.assertEqual(len(result), 1)

        self.assertEqual(
            result[0]["loss_id"],
            "L010"
        )

        self.assertEqual(
            result[0]["ho_category"],
            "PLN (PEMADAMAN)"
        )


    def test_24_valid_unplanned_losses(self):

        result = get_global_loss_categories(
            self.masters,
            "UNPLANNED"
        )

        self.assertEqual(
            {
                row["loss_id"]
                for row in result
            },
            {"L012", "L016"}
        )

        options = get_loss_options(
            self.masters,
            "UNPLANNED"
        )

        self.assertEqual(
            options["L012"],
            "L012 - PLN (MATI LAMPU)"
        )


    def test_25_invalid_loss_classification(self):

        with self.assertRaises(ValueError):

            get_global_loss_categories(
                self.masters,
                "INVALID"
            )


    def test_26_duplicate_loss_id(self):

        self.masters["losses"].append(
            deepcopy(
                self.masters["losses"][0]
            )
        )

        with self.assertRaises(ValueError):

            get_global_loss_categories(
                self.masters,
                "PLANNED"
            )


    def test_27_invalid_master_loss_class(self):

        self.masters["losses"][0][
            "ho_time_class"
        ] = "INVALID"

        with self.assertRaises(ValueError):

            get_global_loss_categories(
                self.masters,
                "PLANNED"
            )


    def test_28_empty_loss_name(self):

        self.masters["losses"][0][
            "ho_category"
        ] = ""

        with self.assertRaises(ValueError):

            get_global_loss_categories(
                self.masters,
                "PLANNED"
            )


    # ======================================
    # F. DATA PROTECTION
    # ======================================

    def test_29_master_data_not_modified(self):

        original = deepcopy(self.masters)

        get_machine_group(
            self.masters,
            "CCM-03"
        )

        get_shared_reject_categories(
            self.masters,
            "CCM-03"
        )

        get_machine_reject_categories(
            self.masters,
            "CCM-03"
        )

        resolve_reject_id(
            self.masters,
            "CCM-03",
            "RG-CCM-01"
        )

        get_global_loss_categories(
            self.masters,
            "PLANNED"
        )

        get_global_loss_categories(
            self.masters,
            "UNPLANNED"
        )

        get_reject_options(
            self.masters,
            "CCM-03"
        )

        get_loss_options(
            self.masters,
            "PLANNED"
        )

        self.assertEqual(
            self.masters,
            original
        )


    def test_30_dropdown_preserves_individual_id(self):

        ccm03 = get_reject_options(
            self.masters,
            "CCM-03"
        )

        ccm04 = get_reject_options(
            self.masters,
            "CCM-04"
        )

        self.assertEqual(
            ccm03["R017"],
            "R017 - Awal start"
        )

        self.assertEqual(
            ccm04["R024"],
            "R024 - Awal start"
        )

        self.assertNotIn("R024", ccm03)

        self.assertNotIn("R017", ccm04)


# ==========================================
# RUN UNIT TESTS
# ==========================================

if __name__ == "__main__":

    unittest.main(verbosity=2)
