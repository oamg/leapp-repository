from leapp.libraries.actor import selinuxapplycustom


def test_users_first_moves_user_before_login():
    commands = [
        "login -a -s docs_u -r 's0-s2:c1' lena",
        "user -a -L s0 -r s0-s2:c1 -R 'user_r' docs_u",
    ]
    assert selinuxapplycustom.users_first(commands) == [
        "user -a -L s0 -r s0-s2:c1 -R 'user_r' docs_u",
        "login -a -s docs_u -r 's0-s2:c1' lena",
    ]


def test_users_first_keeps_relative_order():
    commands = [
        "boolean -m -1 httpd_can_network_connect",
        "login -a -s docs_u -r 's0' kurt",
        "user -a -L s0 -r s0 -R 'user_r' docs_u",
        "login -a -s staff_u -r 's0' lena",
        "user -a -L s0 -r s0 -R 'staff_r' ops_u",
        "port -a -t http_port_t -p tcp 8080",
    ]
    assert selinuxapplycustom.users_first(commands) == [
        "user -a -L s0 -r s0 -R 'user_r' docs_u",
        "user -a -L s0 -r s0 -R 'staff_r' ops_u",
        "boolean -m -1 httpd_can_network_connect",
        "login -a -s docs_u -r 's0' kurt",
        "login -a -s staff_u -r 's0' lena",
        "port -a -t http_port_t -p tcp 8080",
    ]


def test_users_first_without_user_commands():
    commands = ["port -a -t http_port_t -p tcp 8080", "", "login -a -s staff_u lena"]
    assert selinuxapplycustom.users_first(commands) == commands
