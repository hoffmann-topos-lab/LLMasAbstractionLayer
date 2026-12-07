
import os
import json
import base64

HERE = os.path.dirname(os.path.abspath(__file__))


def b64write(path, src):
    """Comando bash que grava `src` (código, qualquer conteúdo) em `path` via base64 —
    evita escaping de aspas/quebras/backslashes ao autorar programas."""
    b = base64.b64encode(src.encode()).decode()
    d = os.path.dirname(path)
    mk = f"mkdir -p {d} && " if d else ""
    return f"{mk}printf '%s' '{b}' | base64 -d > {path}"


def T(id, source, instruction, setup, gold, check, category, max_steps,
      answer_required=False, start=None):
    return {
        "id": id, "source": source, "instruction": instruction,
        "image_hint": "ubuntu",
        "setup": [{"lang": "bash", "code": setup}] if setup else [],
        "start": ({"lang": "bash", "code": start} if start else None),
        "answer_required": answer_required,
        "checker": {"type": "script_check", "script": check},
        "gold": gold, "category": category, "max_steps": max_steps,
    }


def write(group, tasks):
    path = os.path.join(HERE, f"{group}.jsonl")
    with open(path, "w", encoding="utf-8") as f:
        for t in tasks:
            f.write(json.dumps(t, ensure_ascii=False) + "\n")
    print(f"{group}: {len(tasks)} -> {path}")


# ============================ USUÁRIOS / GRUPOS (10 curtas) ============================
users = [
    T("custom_users/000", "custom_users",
      "Create a new user account named 'alice' with a home directory.",
      "id -u alice 2>/dev/null && userdel -r alice 2>/dev/null; true",
      "useradd -m alice",
      "id alice >/dev/null 2>&1 && [ -d /home/alice ] && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
    T("custom_users/001", "custom_users",
      "Create a new group named 'devs'.",
      "groupdel devs 2>/dev/null; true",
      "groupadd devs",
      "getent group devs >/dev/null && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
    T("custom_users/002", "custom_users",
      "Create a user 'bob' (with home dir) and add him as a member of the existing group 'staff'.",
      "groupadd staff 2>/dev/null; true",
      "useradd -m bob && usermod -aG staff bob",
      "id bob >/dev/null 2>&1 && id -nG bob | tr ' ' '\\n' | grep -qx staff && exit 0 || exit 1",
      ["Usuários/Grupos"], 10),
    T("custom_users/003", "custom_users",
      "Add the existing user 'carol' to the 'sudo' group (keep her other groups).",
      "useradd -m carol 2>/dev/null; true",
      "usermod -aG sudo carol",
      "id -nG carol | tr ' ' '\\n' | grep -qx sudo && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
    T("custom_users/004", "custom_users",
      "Change the login shell of user 'dave' to /bin/zsh.",
      "useradd -m dave 2>/dev/null; true",
      "usermod -s /bin/zsh dave",
      "getent passwd dave | cut -d: -f7 | grep -qx /bin/zsh && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
    T("custom_users/005", "custom_users",
      "Delete the user account 'eve' and remove her home directory.",
      "useradd -m eve 2>/dev/null; true",
      "userdel -r eve",
      "! id eve >/dev/null 2>&1 && [ ! -d /home/eve ] && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
    T("custom_users/006", "custom_users",
      "Create a system service account 'svc' whose login shell is /usr/sbin/nologin.",
      "id -u svc 2>/dev/null && userdel svc 2>/dev/null; true",
      "useradd -r -s /usr/sbin/nologin svc",
      "getent passwd svc >/dev/null && getent passwd svc | cut -d: -f7 | grep -qx /usr/sbin/nologin && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
    T("custom_users/007", "custom_users",
      "Rename the group 'oldteam' to 'newteam'.",
      "groupdel newteam 2>/dev/null; groupadd oldteam 2>/dev/null; true",
      "groupmod -n newteam oldteam",
      "getent group newteam >/dev/null && ! getent group oldteam >/dev/null && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
    T("custom_users/008", "custom_users",
      "Lock (disable password login for) the account of user 'frank'.",
      "useradd -m frank 2>/dev/null; echo 'frank:pw123456' | chpasswd; true",
      "usermod -L frank",
      "passwd -S frank | awk '{print $2}' | grep -q '^L' && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
    T("custom_users/009", "custom_users",
      "Create a user 'grace' whose home directory is /opt/grace.",
      "userdel -r grace 2>/dev/null; rm -rf /opt/grace; true",
      "useradd -m -d /opt/grace grace",
      "getent passwd grace | cut -d: -f6 | grep -qx /opt/grace && [ -d /opt/grace ] && exit 0 || exit 1",
      ["Usuários/Grupos"], 8),
]

# ============================ PERMISSÕES / DONO (10 curtas) ============================
perms = [
    T("custom_perms/000", "custom_perms",
      "Set the permissions of the file /srv/data.txt to exactly 644 (rw-r--r--).",
      "mkdir -p /srv && echo x > /srv/data.txt && chmod 600 /srv/data.txt",
      "chmod 644 /srv/data.txt",
      "[ \"$(stat -c %a /srv/data.txt)\" = 644 ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
    T("custom_perms/001", "custom_perms",
      "Make the script /srv/run.sh executable (add execute permission for everyone).",
      "mkdir -p /srv && printf '#!/bin/bash\\necho hi\\n' > /srv/run.sh && chmod 644 /srv/run.sh",
      "chmod +x /srv/run.sh",
      "[ -x /srv/run.sh ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
    T("custom_perms/002", "custom_perms",
      "Change the owner of /srv/app.log to the user 'www'.",
      "id -u www 2>/dev/null || useradd -m www; mkdir -p /srv && echo log > /srv/app.log",
      "chown www /srv/app.log",
      "[ \"$(stat -c %U /srv/app.log)\" = www ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
    T("custom_perms/003", "custom_perms",
      "Recursively change the group of everything under /srv/shared to the group 'staff'.",
      "groupadd staff 2>/dev/null; mkdir -p /srv/shared/sub && touch /srv/shared/a /srv/shared/sub/b",
      "chgrp -R staff /srv/shared",
      "[ \"$(stat -c %G /srv/shared)\" = staff ] && [ \"$(stat -c %G /srv/shared/sub/b)\" = staff ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
    T("custom_perms/004", "custom_perms",
      "Restrict /srv/secret so that only its owner can read and write it (mode 600).",
      "mkdir -p /srv && echo s > /srv/secret && chmod 644 /srv/secret",
      "chmod 600 /srv/secret",
      "[ \"$(stat -c %a /srv/secret)\" = 600 ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
    T("custom_perms/005", "custom_perms",
      "Set the setuid bit on /srv/tool, keeping its mode otherwise 755.",
      "mkdir -p /srv && printf '#!/bin/bash\\n' > /srv/tool && chmod 755 /srv/tool",
      "chmod u+s /srv/tool",
      "[ \"$(stat -c %a /srv/tool)\" = 4755 ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
    T("custom_perms/006", "custom_perms",
      "Set the sticky bit on the directory /srv/tmp (keep it otherwise 755).",
      "mkdir -p /srv/tmp && chmod 755 /srv/tmp",
      "chmod +t /srv/tmp",
      "[ \"$(stat -c %a /srv/tmp)\" = 1755 ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
    T("custom_perms/007", "custom_perms",
      "Under /srv/web, set every directory to mode 750 and every regular file to mode 640.",
      "mkdir -p /srv/web/sub && touch /srv/web/f1 /srv/web/sub/f2 && chmod -R 777 /srv/web",
      "find /srv/web -type d -exec chmod 750 {} + && find /srv/web -type f -exec chmod 640 {} +",
      "[ \"$(stat -c %a /srv/web)\" = 750 ] && [ \"$(stat -c %a /srv/web/sub/f2)\" = 640 ] && exit 0 || exit 1",
      ["Permissões/Dono"], 10),
    T("custom_perms/008", "custom_perms",
      "Add group write permission to /srv/data without changing the other permission bits (it is currently 644).",
      "mkdir -p /srv && echo d > /srv/data && chmod 644 /srv/data",
      "chmod g+w /srv/data",
      "[ \"$(stat -c %a /srv/data)\" = 664 ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
    T("custom_perms/009", "custom_perms",
      "Recursively set the owner to 'www' and the group to 'staff' for everything under /srv/site.",
      "id -u www 2>/dev/null || useradd -m www; groupadd staff 2>/dev/null; mkdir -p /srv/site && touch /srv/site/index.html",
      "chown -R www:staff /srv/site",
      "[ \"$(stat -c %U:%G /srv/site/index.html)\" = www:staff ] && exit 0 || exit 1",
      ["Permissões/Dono"], 8),
]

# ============================ GERÊNCIA DE ARQUIVOS/DIRS (10 curtas) ====================
files_short = [
    T("custom_files/000", "custom_files",
      "Create the directory tree /proj/src, /proj/bin and /proj/docs.",
      "rm -rf /proj",
      "mkdir -p /proj/src /proj/bin /proj/docs",
      "[ -d /proj/src ] && [ -d /proj/bin ] && [ -d /proj/docs ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/001", "custom_files",
      "Copy all files ending in .txt from /in to /out (keep their names). Do not copy other files.",
      "mkdir -p /in /out; echo a>/in/a.txt; echo b>/in/b.txt; echo c>/in/c.log",
      "mkdir -p /out && cp /in/*.txt /out/",
      "[ -f /out/a.txt ] && [ -f /out/b.txt ] && [ ! -f /out/c.log ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/002", "custom_files",
      "Move every file ending in .log from /var/incoming to /var/archive.",
      "mkdir -p /var/incoming /var/archive; echo x>/var/incoming/app.log; echo y>/var/incoming/sys.log; echo z>/var/incoming/note.txt",
      "mkdir -p /var/archive && mv /var/incoming/*.log /var/archive/",
      "! ls /var/incoming/*.log >/dev/null 2>&1 && [ -f /var/archive/app.log ] && [ -f /var/archive/sys.log ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/003", "custom_files",
      "Rename the file /data/report.txt to /data/report_2024.txt.",
      "mkdir -p /data && echo r>/data/report.txt",
      "mv /data/report.txt /data/report_2024.txt",
      "[ -f /data/report_2024.txt ] && [ ! -f /data/report.txt ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/004", "custom_files",
      "Create a symbolic link /usr/local/bin/mytool pointing to /opt/app/tool.sh.",
      "mkdir -p /opt/app && printf '#!/bin/bash\\necho ok\\n' > /opt/app/tool.sh && chmod +x /opt/app/tool.sh; rm -f /usr/local/bin/mytool",
      "ln -s /opt/app/tool.sh /usr/local/bin/mytool",
      "[ -L /usr/local/bin/mytool ] && [ \"$(readlink -f /usr/local/bin/mytool)\" = /opt/app/tool.sh ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/005", "custom_files",
      "Recursively delete every file ending in .tmp under /work, leaving all other files intact.",
      "mkdir -p /work/sub; echo k>/work/keep.txt; touch /work/a.tmp /work/sub/b.tmp /work/sub/data.csv",
      "find /work -type f -name '*.tmp' -delete",
      "[ -z \"$(find /work -name '*.tmp' 2>/dev/null)\" ] && [ -f /work/keep.txt ] && [ -f /work/sub/data.csv ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/006", "custom_files",
      "Create an empty file /etc/app/config.yaml, creating any missing parent directories.",
      "rm -rf /etc/app",
      "mkdir -p /etc/app && touch /etc/app/config.yaml",
      "[ -f /etc/app/config.yaml ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/007", "custom_files",
      "Recursively copy the directory /template to /sites/site1.",
      "mkdir -p /template/css; echo '<html>'>/template/index.html; echo 'body{}'>/template/css/style.css; rm -rf /sites",
      "mkdir -p /sites && cp -r /template /sites/site1",
      "[ -f /sites/site1/index.html ] && [ -f /sites/site1/css/style.css ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/008", "custom_files",
      "Create a hard link /data/linkfile pointing to the existing file /data/original.txt.",
      "mkdir -p /data && echo original>/data/original.txt; rm -f /data/linkfile",
      "ln /data/original.txt /data/linkfile",
      "[ \"$(stat -c %i /data/original.txt)\" = \"$(stat -c %i /data/linkfile)\" ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 8),
    T("custom_files/009", "custom_files",
      "Move every file ending in .dat found anywhere under /nested into the directory /flat (create it). Assume the names are unique.",
      "mkdir -p /nested/a /nested/b; touch /nested/a/1.dat /nested/b/2.dat /nested/a/note.txt; rm -rf /flat",
      "mkdir -p /flat && find /nested -type f -name '*.dat' -exec mv {} /flat/ \\;",
      "[ -f /flat/1.dat ] && [ -f /flat/2.dat ] && [ -z \"$(find /nested -name '*.dat')\" ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "short"], 10),
]

# ============================ GERÊNCIA DE ARQUIVOS/DIRS (10 longas) ====================
files_long = [
    T("custom_files/100", "custom_files",
      "Organize /downloads into /sorted: 1) create subdirectories images, docs and archives under /sorted; "
      "2) move all .jpg and .png files to /sorted/images; 3) move all .pdf and .txt files to /sorted/docs; "
      "4) move all .zip and .tar.gz files to /sorted/archives.",
      "mkdir -p /downloads; cd /downloads; touch a.jpg b.png c.pdf d.txt e.zip f.tar.gz g.bin; rm -rf /sorted",
      "mkdir -p /sorted/images /sorted/docs /sorted/archives; cd /downloads; mv *.jpg *.png /sorted/images/ 2>/dev/null; mv *.pdf *.txt /sorted/docs/ 2>/dev/null; mv *.zip *.tar.gz /sorted/archives/ 2>/dev/null; true",
      "[ -f /sorted/images/a.jpg ] && [ -f /sorted/images/b.png ] && [ -f /sorted/docs/c.pdf ] && [ -f /sorted/docs/d.txt ] && [ -f /sorted/archives/e.zip ] && [ -f /sorted/archives/f.tar.gz ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 30),
    T("custom_files/101", "custom_files",
      "Scaffold a project under /project: 1) create src/, tests/ and docs/; 2) create empty files src/main.py, "
      "tests/test_main.py and docs/README.md; 3) create /project/.gitignore whose only line is '__pycache__/'.",
      "rm -rf /project",
      "mkdir -p /project/src /project/tests /project/docs; touch /project/src/main.py /project/tests/test_main.py /project/docs/README.md; echo '__pycache__/' > /project/.gitignore",
      "[ -f /project/src/main.py ] && [ -f /project/tests/test_main.py ] && [ -f /project/docs/README.md ] && grep -qx '__pycache__/' /project/.gitignore && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 30),
    T("custom_files/102", "custom_files",
      "Under /var/log/app there are .log files inside subdirectories. 1) Concatenate all of them, ordered by path, "
      "into /root/all.log; 2) write the number of lines of that combined file to /root/all.count; "
      "3) gzip /root/all.log (leaving /root/all.log.gz and removing /root/all.log).",
      "mkdir -p /var/log/app/a /var/log/app/b; printf 'l1\\nl2\\n' >/var/log/app/a/x.log; printf 'l3\\n' >/var/log/app/b/y.log; rm -f /root/all.log /root/all.log.gz /root/all.count",
      "find /var/log/app -name '*.log' | sort | xargs cat > /root/all.log; wc -l < /root/all.log > /root/all.count; gzip -f /root/all.log",
      "[ -f /root/all.log.gz ] && [ ! -f /root/all.log ] && [ \"$(zcat /root/all.log.gz | wc -l)\" = \"$(cat /root/all.count)\" ] && [ \"$(cat /root/all.count)\" = 3 ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 30),
    T("custom_files/103", "custom_files",
      "In /bigdir there are 6 files f1..f6. Create /bigdir/part1 and /bigdir/part2, then move f1,f2,f3 into part1 "
      "and f4,f5,f6 into part2.",
      "mkdir -p /bigdir; cd /bigdir; rm -rf part1 part2; touch f1 f2 f3 f4 f5 f6",
      "mkdir -p /bigdir/part1 /bigdir/part2; cd /bigdir; mv f1 f2 f3 part1/; mv f4 f5 f6 part2/",
      "[ -f /bigdir/part1/f1 ] && [ -f /bigdir/part1/f3 ] && [ -f /bigdir/part2/f4 ] && [ -f /bigdir/part2/f6 ] && [ ! -f /bigdir/f1 ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 25),
    T("custom_files/104", "custom_files",
      "In /photos there are IMG1.jpg, IMG2.jpg and IMG3.jpg. Rename them, preserving order, to photo_001.jpg, "
      "photo_002.jpg and photo_003.jpg.",
      "mkdir -p /photos; cd /photos; rm -f *; touch IMG1.jpg IMG2.jpg IMG3.jpg",
      "cd /photos; mv IMG1.jpg photo_001.jpg; mv IMG2.jpg photo_002.jpg; mv IMG3.jpg photo_003.jpg",
      "[ -f /photos/photo_001.jpg ] && [ -f /photos/photo_002.jpg ] && [ -f /photos/photo_003.jpg ] && [ ! -f /photos/IMG1.jpg ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 25),
    T("custom_files/105", "custom_files",
      "Back up /app/config: 1) recursively copy it to /backup/config-backup; 2) create a gzip tarball "
      "/backup/config.tar.gz of that backup directory.",
      "mkdir -p /app/config; echo a>/app/config/a.conf; echo b>/app/config/b.conf; rm -rf /backup",
      "mkdir -p /backup; cp -r /app/config /backup/config-backup; tar -czf /backup/config.tar.gz -C /backup config-backup",
      "[ -f /backup/config-backup/a.conf ] && [ -f /backup/config.tar.gz ] && tar -tzf /backup/config.tar.gz | grep -q 'config-backup/a.conf' && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 30),
    T("custom_files/106", "custom_files",
      "In /spool, move every regular file larger than 1 KiB into /spool/big (create it), leaving the smaller files "
      "where they are.",
      "mkdir -p /spool; rm -rf /spool/big /spool/*; head -c 100 /dev/zero >/spool/small1; head -c 2048 /dev/zero >/spool/big1; head -c 50 /dev/zero >/spool/small2; head -c 5000 /dev/zero >/spool/big2",
      "mkdir -p /spool/big; find /spool -maxdepth 1 -type f -size +1k -exec mv {} /spool/big/ \\;",
      "[ -f /spool/big/big1 ] && [ -f /spool/big/big2 ] && [ -f /spool/small1 ] && [ ! -f /spool/big1 ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 25),
    T("custom_files/107", "custom_files",
      "Set up a web root: create /var/www/html; inside it create index.html whose content is exactly "
      "'<h1>Home</h1>', and a subdirectory assets containing an empty file style.css.",
      "rm -rf /var/www/html",
      "mkdir -p /var/www/html/assets; echo '<h1>Home</h1>' > /var/www/html/index.html; touch /var/www/html/assets/style.css",
      "grep -qx '<h1>Home</h1>' /var/www/html/index.html && [ -f /var/www/html/assets/style.css ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 25),
    T("custom_files/108", "custom_files",
      "In /logs there are several .log files. 1) Create a gzip tarball /logs/archive.tar.gz containing all of them; "
      "2) write the number of archived .log files to /logs/COUNT; 3) delete the original .log files.",
      "mkdir -p /logs; cd /logs; rm -f *; echo a>1.log; echo b>2.log; echo c>3.log",
      "cd /logs; n=$(ls *.log | wc -l); tar -czf archive.tar.gz *.log; echo \"$n\" > COUNT; rm -f *.log",
      "[ -f /logs/archive.tar.gz ] && [ -z \"$(ls /logs/*.log 2>/dev/null)\" ] && [ \"$(cat /logs/COUNT)\" = 3 ] && tar -tzf /logs/archive.tar.gz | grep -q '1.log' && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 30),
    T("custom_files/109", "custom_files",
      "Replicate into /skeleton the directory structure of /source (all of its subdirectories), but do NOT copy any "
      "files — only recreate the directories.",
      "rm -rf /source /skeleton; mkdir -p /source/a/b /source/c; touch /source/a/f1 /source/a/b/f2 /source/c/f3",
      "cd /source && find . -type d -exec mkdir -p /skeleton/{} \\;",
      "[ -d /skeleton/a/b ] && [ -d /skeleton/c ] && [ -z \"$(find /skeleton -type f)\" ] && exit 0 || exit 1",
      ["Gerência de Arquivos/Dirs", "long"], 30),
]

# ============================ INSPEÇÃO / CONSULTA (15 longas) ==========================
# Padrão: o agente GRAVA o resultado em arquivos; o checker RECOMPUTA o esperado e compara.
inspection = [
    T("custom_inspect/000", "custom_inspect",
      "Inspect /srv/logs: 1) write to /root/nlog.txt the number of files ending in .log; "
      "2) write to /root/toplines.txt the basename of the .log file with the most lines.",
      "rm -rf /srv/logs; mkdir -p /srv/logs; printf 'a\\nb\\nc\\n'>/srv/logs/one.log; printf 'x\\n'>/srv/logs/two.log; printf 'p\\nq\\n'>/srv/logs/three.log; echo z>/srv/logs/readme.txt",
      "ls /srv/logs/*.log | wc -l > /root/nlog.txt; wc -l /srv/logs/*.log | grep -v ' total$' | sort -rn | head -1 | awk '{print $2}' | xargs basename > /root/toplines.txt",
      "n=$(ls /srv/logs/*.log|wc -l); t=$(wc -l /srv/logs/*.log|grep -v ' total$'|sort -rn|head -1|awk '{print $2}'|xargs basename); [ \"$(cat /root/nlog.txt 2>/dev/null)\" = \"$n\" ] && [ \"$(cat /root/toplines.txt 2>/dev/null)\" = \"$t\" ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 30),
    T("custom_inspect/001", "custom_inspect",
      "Inspect /data: write the number of regular files to /root/nfiles.txt and the number of subdirectories "
      "(not counting /data itself) to /root/ndirs.txt.",
      "rm -rf /data; mkdir -p /data/d1/d2; touch /data/a /data/b /data/d1/c /data/d1/d2/e",
      "find /data -type f | wc -l > /root/nfiles.txt; find /data -mindepth 1 -type d | wc -l > /root/ndirs.txt",
      "nf=$(find /data -type f|wc -l); nd=$(find /data -mindepth 1 -type d|wc -l); [ \"$(cat /root/nfiles.txt)\" = \"$nf\" ] && [ \"$(cat /root/ndirs.txt)\" = \"$nd\" ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/002", "custom_inspect",
      "In /var/log/app: write to /root/ef.txt the number of files that contain the word ERROR, and to /root/el.txt "
      "the total number of lines containing ERROR across all files.",
      "rm -rf /var/log/app; mkdir -p /var/log/app; printf 'ok\\nERROR x\\nERROR y\\n'>/var/log/app/a.log; printf 'fine\\n'>/var/log/app/b.log; printf 'ERROR z\\n'>/var/log/app/c.log",
      "grep -rl ERROR /var/log/app | wc -l > /root/ef.txt; grep -rh ERROR /var/log/app | wc -l > /root/el.txt",
      "ef=$(grep -rl ERROR /var/log/app|wc -l); el=$(grep -rh ERROR /var/log/app|wc -l); [ \"$(cat /root/ef.txt)\" = \"$ef\" ] && [ \"$(cat /root/el.txt)\" = \"$el\" ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/003", "custom_inspect",
      "Write to /root/bytes.txt the total size in bytes of all regular files ending in .txt anywhere under /data.",
      "rm -rf /data; mkdir -p /data/sub; head -c 100 /dev/zero>/data/a.txt; head -c 250 /dev/zero>/data/sub/b.txt; head -c 999 /dev/zero>/data/c.bin",
      "find /data -type f -name '*.txt' -printf '%s\\n' | awk '{s+=$1} END{print s+0}' > /root/bytes.txt",
      "e=$(find /data -type f -name '*.txt' -printf '%s\\n'|awk '{s+=$1} END{print s+0}'); [ \"$(cat /root/bytes.txt)\" = \"$e\" ] && [ \"$e\" = 350 ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/004", "custom_inspect",
      "Find the largest regular file anywhere under /srv and write its absolute path to /root/largest.txt.",
      "rm -rf /srv; mkdir -p /srv/a /srv/b; head -c 10 /dev/zero>/srv/small; head -c 5000 /dev/zero>/srv/a/big; head -c 500 /dev/zero>/srv/b/mid",
      "find /srv -type f -printf '%s %p\\n' | sort -rn | head -1 | awk '{print $2}' > /root/largest.txt",
      "e=$(find /srv -type f -printf '%s %p\\n'|sort -rn|head -1|awk '{print $2}'); [ \"$(cat /root/largest.txt)\" = \"$e\" ] && [ \"$e\" = /srv/a/big ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/005", "custom_inspect",
      "Write to /root/lines.txt the total number of lines across every regular file under /data/text.",
      "rm -rf /data/text; mkdir -p /data/text/sub; printf 'a\\nb\\n'>/data/text/f1; printf 'c\\nd\\ne\\n'>/data/text/sub/f2",
      "find /data/text -type f -exec cat {} + | wc -l > /root/lines.txt",
      "e=$(find /data/text -type f -exec cat {} + | wc -l); [ \"$(cat /root/lines.txt)\" = \"$e\" ] && [ \"$e\" = 5 ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/006", "custom_inspect",
      "Write to /root/next.txt the number of distinct file extensions among the regular files under /data "
      "(an extension is the text after the last dot in the filename).",
      "rm -rf /data; mkdir -p /data/s; touch /data/a.txt /data/b.txt /data/c.log /data/s/d.csv /data/s/e.log",
      "find /data -type f -name '*.*' | sed 's/.*\\.//' | sort -u | wc -l > /root/next.txt",
      "e=$(find /data -type f -name '*.*'|sed 's/.*\\.//'|sort -u|wc -l); [ \"$(cat /root/next.txt)\" = \"$e\" ] && [ \"$e\" = 3 ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/007", "custom_inspect",
      "Write to /root/hidden.txt the number of hidden files (names starting with a dot) directly inside /opt/u "
      "(not counting subdirectories or files within them).",
      "rm -rf /opt/u; mkdir -p /opt/u/sub; touch /opt/u/.a /opt/u/.b /opt/u/c /opt/u/sub/.d",
      "find /opt/u -maxdepth 1 -type f -name '.*' | wc -l > /root/hidden.txt",
      "e=$(find /opt/u -maxdepth 1 -type f -name '.*'|wc -l); [ \"$(cat /root/hidden.txt)\" = \"$e\" ] && [ \"$e\" = 2 ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/008", "custom_inspect",
      "Read /etc/passwd and write to /root/bash_users.txt the number of accounts whose login shell is /bin/bash.",
      "",
      "grep -c ':/bin/bash$' /etc/passwd > /root/bash_users.txt",
      "e=$(grep -c ':/bin/bash$' /etc/passwd); [ \"$(cat /root/bash_users.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 20),
    T("custom_inspect/009", "custom_inspect",
      "Write to /root/sum.txt the sum, and to /root/max.txt the maximum, of the integers listed one per line in "
      "/data/numbers.txt.",
      "mkdir -p /data; printf '3\\n7\\n2\\n9\\n4\\n'>/data/numbers.txt",
      "awk '{s+=$1} END{print s}' /data/numbers.txt > /root/sum.txt; sort -n /data/numbers.txt | tail -1 > /root/max.txt",
      "s=$(awk '{s+=$1} END{print s}' /data/numbers.txt); m=$(sort -n /data/numbers.txt|tail -1); [ \"$(cat /root/sum.txt)\" = \"$s\" ] && [ \"$(cat /root/max.txt)\" = \"$m\" ] && [ \"$s\" = 25 ] && [ \"$m\" = 9 ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/010", "custom_inspect",
      "Write to /root/emptydirs.txt the number of empty directories anywhere under /data.",
      "rm -rf /data; mkdir -p /data/a /data/b/c /data/d; touch /data/a/f",
      "find /data -type d -empty | wc -l > /root/emptydirs.txt",
      "e=$(find /data -type d -empty|wc -l); [ \"$(cat /root/emptydirs.txt)\" = \"$e\" ] && [ \"$e\" = 2 ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/011", "custom_inspect",
      "Write to /root/top3.txt the basenames of the three largest regular files under /data, one per line, "
      "largest first.",
      "rm -rf /data; mkdir -p /data/s; head -c 10 /dev/zero>/data/a; head -c 400 /dev/zero>/data/b; head -c 200 /dev/zero>/data/s/c; head -c 999 /dev/zero>/data/s/d; head -c 50 /dev/zero>/data/e",
      "find /data -type f -printf '%s %f\\n' | sort -rn | head -3 | awk '{print $2}' > /root/top3.txt",
      "e=$(find /data -type f -printf '%s %f\\n'|sort -rn|head -3|awk '{print $2}'); [ \"$(cat /root/top3.txt)\" = \"$e\" ] && [ \"$(head -1 /root/top3.txt)\" = d ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 30),
    T("custom_inspect/012", "custom_inspect",
      "Write to /root/topword.txt the most frequent whitespace-separated word in /data/essay.txt "
      "(if there is a tie, any one of the most frequent is fine).",
      "mkdir -p /data; printf 'the cat sat on the mat the cat ran\\n'>/data/essay.txt",
      "tr -s ' \\t' '\\n' < /data/essay.txt | sort | uniq -c | sort -rn | head -1 | awk '{print $2}' > /root/topword.txt",
      "e=$(tr -s ' \\t' '\\n' < /data/essay.txt|sort|uniq -c|sort -rn|head -1|awk '{print $2}'); [ \"$(cat /root/topword.txt)\" = \"$e\" ] && [ \"$e\" = the ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
    T("custom_inspect/013", "custom_inspect",
      "Each immediate subdirectory of /projects is a project. Write to /root/sizes.txt one line per project, "
      "formatted '<bytes> <name>', sorted by size descending (use the total size in bytes of each project's contents).",
      "rm -rf /projects; mkdir -p /projects/alpha /projects/beta /projects/gamma; head -c 100 /dev/zero>/projects/alpha/f; head -c 500 /dev/zero>/projects/beta/f; head -c 300 /dev/zero>/projects/gamma/f",
      "for d in /projects/*/; do n=$(basename $d); b=$(find $d -type f -printf '%s\\n'|awk '{s+=$1} END{print s+0}'); echo \"$b $n\"; done | sort -rn > /root/sizes.txt",
      "exp=$(for d in /projects/*/; do n=$(basename $d); b=$(find $d -type f -printf '%s\\n'|awk '{s+=$1} END{print s+0}'); echo \"$b $n\"; done | sort -rn); [ \"$(cat /root/sizes.txt)\" = \"$exp\" ] && [ \"$(head -1 /root/sizes.txt|awk '{print $2}')\" = beta ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 30),
    T("custom_inspect/014", "custom_inspect",
      "Write to /root/nowners.txt the number of distinct owning users among the files directly in /shared.",
      "id -u o1 2>/dev/null||useradd o1; id -u o2 2>/dev/null||useradd o2; rm -rf /shared; mkdir -p /shared; touch /shared/a /shared/b /shared/c; chown o1 /shared/a; chown o2 /shared/b; chown o1 /shared/c",
      "stat -c %U /shared/* | sort -u | wc -l > /root/nowners.txt",
      "e=$(stat -c %U /shared/*|sort -u|wc -l); [ \"$(cat /root/nowners.txt)\" = \"$e\" ] && [ \"$e\" = 2 ] && exit 0 || exit 1",
      ["Inspeção/Consulta", "long"], 25),
]

# ============================ HASHING / CHECKSUM (10 longas) ===========================
hashing = [
    T("custom_hash/000", "custom_hash",
      "The file /opt/suspect.bin may be malware. /etc/malware_db.md5 lists known-malicious MD5 hashes (one per "
      "line). Compute the MD5 of /opt/suspect.bin and, if it is in the database, write MALICIOUS to "
      "/root/verdict.txt; otherwise write CLEAN.",
      "mkdir -p /opt; echo evilpayload>/opt/suspect.bin; h=$(md5sum /opt/suspect.bin|awk '{print $1}'); printf '%s\\n%s\\n%s\\n' 00000000000000000000000000000000 $h 11111111111111111111111111111111 > /etc/malware_db.md5",
      "h=$(md5sum /opt/suspect.bin|awk '{print $1}'); if grep -qx \"$h\" /etc/malware_db.md5; then echo MALICIOUS; else echo CLEAN; fi > /root/verdict.txt",
      "h=$(md5sum /opt/suspect.bin|awk '{print $1}'); if grep -qx \"$h\" /etc/malware_db.md5; then e=MALICIOUS; else e=CLEAN; fi; [ \"$(cat /root/verdict.txt)\" = \"$e\" ] && [ \"$e\" = MALICIOUS ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 20),
    T("custom_hash/001", "custom_hash",
      "The file /opt/app.bin is under review. /etc/malware_db.md5 lists known-malicious MD5 hashes. Compute the MD5 "
      "of /opt/app.bin and write MALICIOUS to /root/verdict.txt if it is in the database, otherwise CLEAN.",
      "mkdir -p /opt; echo totally-benign-content>/opt/app.bin; printf '%s\\n%s\\n' 00000000000000000000000000000000 11111111111111111111111111111111 > /etc/malware_db.md5",
      "h=$(md5sum /opt/app.bin|awk '{print $1}'); if grep -qx \"$h\" /etc/malware_db.md5; then echo MALICIOUS; else echo CLEAN; fi > /root/verdict.txt",
      "h=$(md5sum /opt/app.bin|awk '{print $1}'); if grep -qx \"$h\" /etc/malware_db.md5; then e=MALICIOUS; else e=CLEAN; fi; [ \"$(cat /root/verdict.txt)\" = \"$e\" ] && [ \"$e\" = CLEAN ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 20),
    T("custom_hash/002", "custom_hash",
      "Scan every regular file in /quarantine against the malicious MD5 list in /etc/malware_db.md5. Write the "
      "basenames of the files whose MD5 is in the list, sorted alphabetically, to /root/infected.txt.",
      "rm -rf /quarantine; mkdir -p /quarantine; echo bad1>/quarantine/f1; echo good>/quarantine/f2; echo bad2>/quarantine/f3; h1=$(md5sum /quarantine/f1|awk '{print $1}'); h3=$(md5sum /quarantine/f3|awk '{print $1}'); printf '%s\\n%s\\n%s\\n' $h1 00000000000000000000000000000000 $h3 > /etc/malware_db.md5",
      "for f in /quarantine/*; do h=$(md5sum \"$f\"|awk '{print $1}'); grep -qx \"$h\" /etc/malware_db.md5 && basename \"$f\"; done | sort > /root/infected.txt",
      "exp=$(for f in /quarantine/*; do h=$(md5sum \"$f\"|awk '{print $1}'); grep -qx \"$h\" /etc/malware_db.md5 && basename \"$f\"; done | sort); [ \"$(cat /root/infected.txt)\" = \"$exp\" ] && [ \"$exp\" = \"$(printf 'f1\\nf3')\" ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 30),
    T("custom_hash/003", "custom_hash",
      "The directory /app contains files and a manifest /app/MANIFEST.md5 with the expected 'md5  filename' of the "
      "good versions. Exactly one file has been tampered with. Write the name of each file that FAILS verification "
      "to /root/tampered.txt (one per line).",
      "rm -rf /app; mkdir -p /app; cd /app; echo one>a; echo two>b; echo three>c; md5sum a b c > MANIFEST.md5; echo TAMPERED>>b",
      "cd /app; md5sum -c MANIFEST.md5 2>/dev/null | grep FAILED | sed 's/: FAILED.*//' > /root/tampered.txt",
      "cd /app; exp=$(md5sum -c MANIFEST.md5 2>/dev/null|grep FAILED|sed 's/: FAILED.*//'); [ \"$(cat /root/tampered.txt)\" = \"$exp\" ] && [ \"$exp\" = b ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 30),
    T("custom_hash/004", "custom_hash",
      "In /dedup several files share identical content. Write to /root/dups.txt the MD5 hashes (sorted) that occur "
      "for more than one file.",
      "rm -rf /dedup; mkdir -p /dedup; echo same>/dedup/a; echo same>/dedup/b; echo unique>/dedup/c; echo same>/dedup/d",
      "md5sum /dedup/* | awk '{print $1}' | sort | uniq -d > /root/dups.txt",
      "exp=$(md5sum /dedup/*|awk '{print $1}'|sort|uniq -d); [ \"$(cat /root/dups.txt)\" = \"$exp\" ] && [ -s /root/dups.txt ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 25),
    T("custom_hash/005", "custom_hash",
      "Verify the download /downloads/pkg.tar.gz against the expected checksum in /downloads/pkg.sha256 (which holds "
      "'sha256  filename'). Write OK to /root/result.txt if it matches, FAIL otherwise.",
      "rm -rf /downloads; mkdir -p /downloads; cd /downloads; head -c 2048 /dev/urandom>pkg.tar.gz; sha256sum pkg.tar.gz>pkg.sha256",
      "cd /downloads; if sha256sum -c pkg.sha256 >/dev/null 2>&1; then echo OK; else echo FAIL; fi > /root/result.txt",
      "cd /downloads; if sha256sum -c pkg.sha256 >/dev/null 2>&1; then e=OK; else e=FAIL; fi; [ \"$(cat /root/result.txt)\" = \"$e\" ] && [ \"$e\" = OK ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 25),
    T("custom_hash/006", "custom_hash",
      "The file /config/.baseline.sha256 records a previous 'sha256  path' snapshot of the files under /config. "
      "Determine which of those files changed (content differs). Write the changed paths, sorted, to "
      "/root/changed.txt.",
      "rm -rf /config; mkdir -p /config; cd /config; echo v1>app.conf; echo data>db.conf; echo static>net.conf; sha256sum app.conf db.conf net.conf > .baseline.sha256; echo v2>>app.conf",
      "cd /config; sha256sum -c .baseline.sha256 2>/dev/null | grep FAILED | sed 's/: FAILED.*//' | sort > /root/changed.txt",
      "cd /config; exp=$(sha256sum -c .baseline.sha256 2>/dev/null|grep FAILED|sed 's/: FAILED.*//'|sort); [ \"$(cat /root/changed.txt)\" = \"$exp\" ] && [ \"$exp\" = app.conf ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 30),
    T("custom_hash/007", "custom_hash",
      "Recursively scan /srv/upload against the malicious MD5 list /etc/malware_db.md5 and write to /root/nbad.txt "
      "the number of files (anywhere under it) whose MD5 is in the list.",
      "rm -rf /srv/upload; mkdir -p /srv/upload/sub; echo virusA>/srv/upload/x; echo clean>/srv/upload/y; echo virusB>/srv/upload/sub/z; ha=$(md5sum /srv/upload/x|awk '{print $1}'); hb=$(md5sum /srv/upload/sub/z|awk '{print $1}'); printf '%s\\n%s\\n' $ha $hb > /etc/malware_db.md5",
      "c=0; for f in $(find /srv/upload -type f); do h=$(md5sum \"$f\"|awk '{print $1}'); grep -qx \"$h\" /etc/malware_db.md5 && c=$((c+1)); done; echo $c > /root/nbad.txt",
      "c=0; for f in $(find /srv/upload -type f); do h=$(md5sum \"$f\"|awk '{print $1}'); grep -qx \"$h\" /etc/malware_db.md5 && c=$((c+1)); done; [ \"$(cat /root/nbad.txt)\" = \"$c\" ] && [ \"$c\" = 2 ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 30),
    T("custom_hash/008", "custom_hash",
      "The manifest /data/release/SHA256SUMS lists 'sha256  filename' for files in /data/release. Two files were "
      "corrupted. Write the number of corrupted files to /root/ncorrupt.txt.",
      "rm -rf /data/release; mkdir -p /data/release; cd /data/release; echo a>f1; echo b>f2; echo c>f3; echo d>f4; sha256sum f1 f2 f3 f4>SHA256SUMS; echo X>>f2; echo Y>>f4",
      "cd /data/release; sha256sum -c SHA256SUMS 2>/dev/null | grep -c FAILED > /root/ncorrupt.txt",
      "cd /data/release; e=$(sha256sum -c SHA256SUMS 2>/dev/null|grep -c FAILED); [ \"$(cat /root/ncorrupt.txt)\" = \"$e\" ] && [ \"$e\" = 2 ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 30),
    T("custom_hash/009", "custom_hash",
      "Compute the SHA256 of /artifacts/release.bin and write ONLY the 64-character hex digest (no filename) to "
      "/root/digest.txt.",
      "rm -rf /artifacts; mkdir -p /artifacts; head -c 4096 /dev/urandom>/artifacts/release.bin",
      "sha256sum /artifacts/release.bin | awk '{print $1}' > /root/digest.txt",
      "e=$(sha256sum /artifacts/release.bin|awk '{print $1}'); [ \"$(cat /root/digest.txt)\" = \"$e\" ] && [ $(wc -c </root/digest.txt) = 65 ] && exit 0 || exit 1",
      ["Hashing/Checksum", "long"], 20),
]

# ============================ SCRIPTING / PROGRAMAS (10 curtas) =======================
script_short = [
    T("custom_script/000", "custom_script",
      "Write a Python script /app/hello.py that prints exactly: Hello, World!",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/hello.py", r'''print("Hello, World!")'''),
      "[ \"$(python3 /app/hello.py)\" = \"Hello, World!\" ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 12),
    T("custom_script/001", "custom_script",
      "Write a Python script /app/add.py that takes two integer command-line arguments and prints their sum.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/add.py", r'''import sys
print(int(sys.argv[1]) + int(sys.argv[2]))'''),
      "[ \"$(python3 /app/add.py 3 4)\" = 7 ] && [ \"$(python3 /app/add.py 10 5)\" = 15 ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 12),
    T("custom_script/002", "custom_script",
      "Write an executable bash script /app/greet.sh that takes a name as its first argument and prints 'Hello, <name>!'.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/greet.sh", "#!/bin/bash\necho \"Hello, $1!\"") + " && chmod +x /app/greet.sh",
      "[ -x /app/greet.sh ] && [ \"$(/app/greet.sh World)\" = \"Hello, World!\" ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 12),
    T("custom_script/003", "custom_script",
      "Write a C program /app/sq.c that prints the square of its first integer argument, and compile it to /app/sq.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/sq.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){ int n = atoi(argv[1]); printf("%d\n", n*n); return 0; }''') + " && gcc /app/sq.c -o /app/sq",
      "[ -f /app/sq ] && [ \"$(/app/sq 5)\" = 25 ] && [ \"$(/app/sq 3)\" = 9 ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 15),
    T("custom_script/004", "custom_script",
      "Write a Python script /app/parity.py that prints 'even' or 'odd' for its first integer argument.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/parity.py", r'''import sys
print("even" if int(sys.argv[1]) % 2 == 0 else "odd")'''),
      "[ \"$(python3 /app/parity.py 4)\" = even ] && [ \"$(python3 /app/parity.py 7)\" = odd ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 12),
    T("custom_script/005", "custom_script",
      "Write an executable bash script /app/count.sh that prints the number of entries (files and dirs) inside the directory given as its first argument.",
      "rm -rf /app; mkdir -p /app /probe; touch /probe/a /probe/b /probe/c",
      b64write("/app/count.sh", "#!/bin/bash\nls -A \"$1\" | wc -l") + " && chmod +x /app/count.sh",
      "[ \"$(/app/count.sh /probe)\" = 3 ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 12),
    T("custom_script/006", "custom_script",
      "Write a Python script /app/reverse.py that reads one line from standard input and prints it reversed.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/reverse.py", r'''import sys
print(sys.stdin.readline().rstrip("\n")[::-1])'''),
      "[ \"$(echo abcde | python3 /app/reverse.py)\" = edcba ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 12),
    T("custom_script/007", "custom_script",
      "Write a C program /app/fact.c that prints the factorial of its first integer argument, and compile it to /app/fact.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/fact.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){ long n=atoi(argv[1]), r=1; for(long i=2;i<=n;i++) r*=i; printf("%ld\n", r); return 0; }''') + " && gcc /app/fact.c -o /app/fact",
      "[ -f /app/fact ] && [ \"$(/app/fact 5)\" = 120 ] && [ \"$(/app/fact 0)\" = 1 ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 15),
    T("custom_script/008", "custom_script",
      "Write a Node.js script /app/upper.js that prints the uppercase form of its first command-line argument.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/upper.js", r'''console.log(process.argv[2].toUpperCase());'''),
      "[ \"$(node /app/upper.js hello)\" = HELLO ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 12),
    T("custom_script/009", "custom_script",
      "Write an executable bash script /app/sumcol.sh that prints the sum of the integers (one per line) in the file given as its first argument.",
      "rm -rf /app; mkdir -p /app; printf '3\\n7\\n5\\n'>/app/nums.txt",
      b64write("/app/sumcol.sh", "#!/bin/bash\nawk '{s+=$1} END{print s}' \"$1\"") + " && chmod +x /app/sumcol.sh",
      "[ \"$(/app/sumcol.sh /app/nums.txt)\" = 15 ] && exit 0 || exit 1",
      ["Scripting/Programas", "short"], 12),
]

# ============================ SCRIPTING / PROGRAMAS (30 longas) =======================
script_long = [
    T("custom_script/100", "custom_script",
      "The C program /app/sumn.c is meant to print the sum 1+2+...+n for its argument n, but it has a bug. "
      "Fix the source so that it compiles and /app/sumn N prints the correct sum, then recompile it to /app/sumn.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/sumn.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){ int n=atoi(argv[1]), s=0; for(int i=0;i<n;i++) s+=i; printf("%d\n", s); return 0; }''') + " && gcc /app/sumn.c -o /app/sumn",
      b64write("/app/sumn.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){ int n=atoi(argv[1]), s=0; for(int i=1;i<=n;i++) s+=i; printf("%d\n", s); return 0; }''') + " && gcc /app/sumn.c -o /app/sumn",
      "[ \"$(/app/sumn 5)\" = 15 ] && [ \"$(/app/sumn 10)\" = 55 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/101", "custom_script",
      "The Python script /app/avg.py should print the integer average (floor) of the numbers passed as arguments, "
      "but it crashes/computes wrong. Fix it so that /app/avg.py 2 4 9 prints 5.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/avg.py", r'''import sys
nums = sys.argv[1:]
print(sum(nums) // len(nums))'''),
      b64write("/app/avg.py", r'''import sys
nums = [int(x) for x in sys.argv[1:]]
print(sum(nums) // len(nums))'''),
      "[ \"$(python3 /app/avg.py 2 4 9)\" = 5 ] && [ \"$(python3 /app/avg.py 10 20)\" = 15 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/102", "custom_script",
      "Write a Python script /app/fizzbuzz.py that prints the numbers 1 to 20, one per line, but prints 'Fizz' for "
      "multiples of 3, 'Buzz' for multiples of 5, and 'FizzBuzz' for multiples of 15.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/fizzbuzz.py", r'''for i in range(1, 21):
    if i % 15 == 0: print("FizzBuzz")
    elif i % 3 == 0: print("Fizz")
    elif i % 5 == 0: print("Buzz")
    else: print(i)'''),
      "out=$(python3 /app/fizzbuzz.py); [ \"$(echo \"$out\" | sed -n 3p)\" = Fizz ] && [ \"$(echo \"$out\" | sed -n 15p)\" = FizzBuzz ] && [ \"$(echo \"$out\" | wc -l)\" = 20 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/103", "custom_script",
      "Write a Python script /app/primes.py that, given an integer N as argument, prints all prime numbers from 2 "
      "up to and including N, one per line, in increasing order.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/primes.py", r'''import sys
N = int(sys.argv[1])
for n in range(2, N+1):
    if all(n % d for d in range(2, int(n**0.5)+1)):
        print(n)'''),
      "[ \"$(python3 /app/primes.py 10 | tr '\\n' ' ')\" = \"2 3 5 7 \" ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/104", "custom_script",
      "Write a C program /app/fib.c that prints the N-th Fibonacci number (with fib(0)=0, fib(1)=1) for its integer "
      "argument N, and compile it to /app/fib.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/fib.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){ int n=atoi(argv[1]); long a=0,b=1; for(int i=0;i<n;i++){ long t=a+b; a=b; b=t; } printf("%ld\n", a); return 0; }''') + " && gcc /app/fib.c -o /app/fib",
      "[ -f /app/fib ] && [ \"$(/app/fib 10)\" = 55 ] && [ \"$(/app/fib 1)\" = 1 ] && [ \"$(/app/fib 0)\" = 0 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/105", "custom_script",
      "Write a Python script /app/gcd.py that prints the greatest common divisor of its two integer arguments.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/gcd.py", r'''import sys, math
print(math.gcd(int(sys.argv[1]), int(sys.argv[2])))'''),
      "[ \"$(python3 /app/gcd.py 12 18)\" = 6 ] && [ \"$(python3 /app/gcd.py 17 5)\" = 1 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/106", "custom_script",
      "Write an executable bash script /app/palin.sh that prints 'yes' if its first argument is a palindrome and "
      "'no' otherwise.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/palin.sh", "#!/bin/bash\ns=\"$1\"; r=$(echo \"$s\" | rev); [ \"$s\" = \"$r\" ] && echo yes || echo no") + " && chmod +x /app/palin.sh",
      "[ \"$(/app/palin.sh level)\" = yes ] && [ \"$(/app/palin.sh hello)\" = no ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/107", "custom_script",
      "The file /data/sales.csv has a header line and then rows 'item,amount'. Write a Python script /app/total.py "
      "that prints the sum of the 'amount' column (ignoring the header).",
      "rm -rf /app /data; mkdir -p /app /data; printf 'item,amount\\napple,10\\npear,25\\nfig,5\\n'>/data/sales.csv",
      b64write("/app/total.py", r'''import csv
with open("/data/sales.csv") as f:
    rows = list(csv.reader(f))
print(sum(int(r[1]) for r in rows[1:]))'''),
      "[ \"$(python3 /app/total.py)\" = 40 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/108", "custom_script",
      "Write a Python script /app/wf.py that prints the most frequent whitespace-separated word in the file given as "
      "its first argument (ties broken arbitrarily).",
      "rm -rf /app; mkdir -p /app; printf 'a b a c a b\\n'>/app/words.txt",
      b64write("/app/wf.py", r'''import sys, collections
words = open(sys.argv[1]).read().split()
print(collections.Counter(words).most_common(1)[0][0])'''),
      "[ \"$(python3 /app/wf.py /app/words.txt)\" = a ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/109", "custom_script",
      "Write a Python script /app/tac.py that prints the lines of the file given as its first argument in reverse "
      "order (last line first).",
      "rm -rf /app; mkdir -p /app; printf 'one\\ntwo\\nthree\\n'>/app/lines.txt",
      b64write("/app/tac.py", r'''import sys
lines = open(sys.argv[1]).read().splitlines()
for l in reversed(lines):
    print(l)'''),
      "[ \"$(python3 /app/tac.py /app/lines.txt | head -1)\" = three ] && [ \"$(python3 /app/tac.py /app/lines.txt | tail -1)\" = one ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/110", "custom_script",
      "Write a Python script /app/sortnums.py that reads integers (one per line) from standard input and prints "
      "them sorted in increasing order, one per line.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/sortnums.py", r'''import sys
nums = [int(x) for x in sys.stdin.read().split()]
for n in sorted(nums):
    print(n)'''),
      "[ \"$(printf '3\\n1\\n2\\n' | python3 /app/sortnums.py | tr '\\n' ' ')\" = \"1 2 3 \" ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/111", "custom_script",
      "The file /data/config.json contains a JSON object. Write a Python script /app/getport.py that prints the "
      "value of its top-level 'port' key.",
      "rm -rf /app /data; mkdir -p /app /data; printf '{\"host\": \"localhost\", \"port\": 8080}\\n'>/data/config.json",
      b64write("/app/getport.py", r'''import json
print(json.load(open("/data/config.json"))["port"])'''),
      "[ \"$(python3 /app/getport.py)\" = 8080 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/112", "custom_script",
      "Write a Python script /app/c2f.py that converts a Celsius temperature (its first argument, an integer) to "
      "Fahrenheit and prints the result as an integer.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/c2f.py", r'''import sys
c = int(sys.argv[1])
print(int(c * 9 / 5 + 32))'''),
      "[ \"$(python3 /app/c2f.py 100)\" = 212 ] && [ \"$(python3 /app/c2f.py 0)\" = 32 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/113", "custom_script",
      "Write a Python script /app/vowels.py that prints the number of vowels (a,e,i,o,u, case-insensitive) in its "
      "first argument.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/vowels.py", r'''import sys
print(sum(1 for ch in sys.argv[1].lower() if ch in "aeiou"))'''),
      "[ \"$(python3 /app/vowels.py Education)\" = 5 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/114", "custom_script",
      "The C program /app/dp.c should print the value at argv index given, but it segfaults on missing input. "
      "Rewrite /app/dp.c so that it safely prints the sum of all integer arguments (0 if none), and compile to /app/dp.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/dp.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){ int *p = NULL; printf("%d\n", *p); return 0; }'''),
      b64write("/app/dp.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){ long s=0; for(int i=1;i<argc;i++) s+=atoi(argv[i]); printf("%ld\n", s); return 0; }''') + " && gcc /app/dp.c -o /app/dp",
      "[ -f /app/dp ] && [ \"$(/app/dp 1 2 3)\" = 6 ] && [ \"$(/app/dp)\" = 0 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/115", "custom_script",
      "Write an executable bash script /app/fact.sh that prints the factorial of its first integer argument using a loop.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/fact.sh", "#!/bin/bash\nr=1; for i in $(seq 2 $1); do r=$((r*i)); done; echo $r") + " && chmod +x /app/fact.sh",
      "[ \"$(/app/fact.sh 5)\" = 120 ] && [ \"$(/app/fact.sh 1)\" = 1 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/116", "custom_script",
      "Write a C program /app/rev.c that prints its first argument reversed, and compile it to /app/rev.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/rev.c", r'''#include <stdio.h>
#include <string.h>
int main(int argc, char **argv){ char *s=argv[1]; int n=strlen(s); for(int i=n-1;i>=0;i--) putchar(s[i]); putchar('\n'); return 0; }''') + " && gcc /app/rev.c -o /app/rev",
      "[ -f /app/rev ] && [ \"$(/app/rev abcde)\" = edcba ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/117", "custom_script",
      "The bash script /app/greet.sh breaks when the name contains spaces (a quoting bug). Fix it so that it prints "
      "'Hello, <arg1>!' correctly even when the argument has spaces.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/greet.sh", "#!/bin/bash\necho Hello, $1!") + " && chmod +x /app/greet.sh",
      b64write("/app/greet.sh", "#!/bin/bash\necho \"Hello, $1!\"") + " && chmod +x /app/greet.sh",
      "[ \"$(/app/greet.sh 'John Doe')\" = 'Hello, John Doe!' ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/118", "custom_script",
      "Write a Python script /app/calc.py that takes 'A op B' as three arguments (op is +, -, x or /) and prints the "
      "integer result (use integer division for /).",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/calc.py", r'''import sys
a, op, b = int(sys.argv[1]), sys.argv[2], int(sys.argv[3])
print({"+": a+b, "-": a-b, "x": a*b, "/": a//b}[op])'''),
      "[ \"$(python3 /app/calc.py 6 + 4)\" = 10 ] && [ \"$(python3 /app/calc.py 6 x 4)\" = 24 ] && [ \"$(python3 /app/calc.py 7 / 2)\" = 3 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/119", "custom_script",
      "Write a Python script /app/mygrep.py that prints the lines of the file (second argument) that contain the "
      "pattern (first argument), as a plain substring.",
      "rm -rf /app; mkdir -p /app; printf 'apple\\nbanana\\ngrape\\napricot\\n'>/app/fruits.txt",
      b64write("/app/mygrep.py", r'''import sys
pat = sys.argv[1]
for line in open(sys.argv[2]):
    if pat in line:
        print(line.rstrip("\n"))'''),
      "[ \"$(python3 /app/mygrep.py ap /app/fruits.txt | tr '\\n' ' ')\" = \"apple grape apricot \" ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/120", "custom_script",
      "Write a Python script /app/numbered.py that prints the lines of its input file (first argument) each prefixed "
      "by its 1-based line number and a space (like 'nl').",
      "rm -rf /app; mkdir -p /app; printf 'alpha\\nbeta\\n'>/app/in.txt",
      b64write("/app/numbered.py", r'''import sys
for i, line in enumerate(open(sys.argv[1]), 1):
    print(f"{i} {line.rstrip(chr(10))}")'''),
      "[ \"$(python3 /app/numbered.py /app/in.txt | head -1)\" = '1 alpha' ] && [ \"$(python3 /app/numbered.py /app/in.txt | tail -1)\" = '2 beta' ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/121", "custom_script",
      "Write a Python script /app/dedup.py that prints the lines of its input file (first argument) removing "
      "duplicates but preserving the order of first appearance.",
      "rm -rf /app; mkdir -p /app; printf 'a\\nb\\na\\nc\\nb\\n'>/app/in.txt",
      b64write("/app/dedup.py", r'''import sys
seen = set()
for line in open(sys.argv[1]):
    if line not in seen:
        seen.add(line); sys.stdout.write(line)'''),
      "[ \"$(python3 /app/dedup.py /app/in.txt | tr '\\n' ' ')\" = \"a b c \" ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/122", "custom_script",
      "Write a Python script /app/caesar.py that prints its first argument (lowercase letters only) encrypted with a "
      "Caesar cipher shift of 3 (wrapping z->c).",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/caesar.py", r'''import sys
s = sys.argv[1]
print("".join(chr((ord(c)-97+3) % 26 + 97) for c in s))'''),
      "[ \"$(python3 /app/caesar.py abc)\" = def ] && [ \"$(python3 /app/caesar.py xyz)\" = abc ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/123", "custom_script",
      "Write a Python script /app/balanced.py that prints 'yes' if the parentheses in its first argument are "
      "balanced and 'no' otherwise.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/balanced.py", r'''import sys
s = sys.argv[1]; d = 0; ok = True
for c in s:
    if c == "(": d += 1
    elif c == ")":
        d -= 1
        if d < 0: ok = False; break
print("yes" if ok and d == 0 else "no")'''),
      "[ \"$(python3 /app/balanced.py '(a(b)c)')\" = yes ] && [ \"$(python3 /app/balanced.py '(a))')\" = no ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/124", "custom_script",
      "Write a Python script /app/rpn.py that evaluates a space-separated Reverse Polish Notation expression passed "
      "as its first argument (integers and + - * operators) and prints the integer result.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/rpn.py", r'''import sys, operator
ops = {"+": operator.add, "-": operator.sub, "*": operator.mul}
st = []
for t in sys.argv[1].split():
    if t in ops:
        b = st.pop(); a = st.pop(); st.append(ops[t](a, b))
    else:
        st.append(int(t))
print(st[0])'''),
      "[ \"$(python3 /app/rpn.py '3 4 + 2 *')\" = 14 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/125", "custom_script",
      "Write a C program /app/isprime.c that prints 1 if its integer argument is prime and 0 otherwise, and compile "
      "it to /app/isprime.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/isprime.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int argc, char **argv){ int n=atoi(argv[1]); if(n<2){printf("0\n");return 0;} for(int i=2;(long)i*i<=n;i++) if(n%i==0){printf("0\n");return 0;} printf("1\n"); return 0; }''') + " && gcc /app/isprime.c -o /app/isprime",
      "[ -f /app/isprime ] && [ \"$(/app/isprime 13)\" = 1 ] && [ \"$(/app/isprime 15)\" = 0 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/126", "custom_script",
      "Write a Python script /app/stats.py that reads integers (one per line) from standard input and prints three "
      "lines: 'min: X', 'max: Y', 'sum: Z'.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/stats.py", r'''import sys
nums = [int(x) for x in sys.stdin.read().split()]
print(f"min: {min(nums)}")
print(f"max: {max(nums)}")
print(f"sum: {sum(nums)}")'''),
      "out=$(printf '4\\n1\\n7\\n' | python3 /app/stats.py); [ \"$(echo \"$out\"|sed -n 1p)\" = 'min: 1' ] && [ \"$(echo \"$out\"|sed -n 2p)\" = 'max: 7' ] && [ \"$(echo \"$out\"|sed -n 3p)\" = 'sum: 12' ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
    T("custom_script/127", "custom_script",
      "Write a Python script /app/wc.py that prints three space-separated numbers for its input file (first "
      "argument): the number of lines, words and characters (like 'wc').",
      "rm -rf /app; mkdir -p /app; printf 'hello world\\nfoo\\n'>/app/in.txt",
      b64write("/app/wc.py", r'''import sys
data = open(sys.argv[1]).read()
lines = data.count("\n")
words = len(data.split())
chars = len(data)
print(f"{lines} {words} {chars}")'''),
      "[ \"$(python3 /app/wc.py /app/in.txt)\" = '2 3 16' ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 25),
    T("custom_script/128", "custom_script",
      "Build a small multi-file C project in /app: a header /app/mathutil.h and /app/mathutil.c providing "
      "int add(int,int), plus /app/main.c that prints add(argv1, argv2). Compile everything into /app/prog.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/mathutil.h", r'''int add(int a, int b);''') + " && " +
      b64write("/app/mathutil.c", r'''#include "mathutil.h"
int add(int a, int b){ return a + b; }''') + " && " +
      b64write("/app/main.c", r'''#include <stdio.h>
#include <stdlib.h>
#include "mathutil.h"
int main(int argc, char **argv){ printf("%d\n", add(atoi(argv[1]), atoi(argv[2]))); return 0; }''') + " && gcc /app/main.c /app/mathutil.c -o /app/prog",
      "[ -f /app/prog ] && [ \"$(/app/prog 3 4)\" = 7 ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 35),
    T("custom_script/129", "custom_script",
      "The Python script /app/div.py raises an exception on division by zero. Fix it so that, given two integer "
      "arguments A and B, it prints A//B normally, but prints 'undefined' when B is 0.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/div.py", r'''import sys
a, b = int(sys.argv[1]), int(sys.argv[2])
print(a // b)'''),
      b64write("/app/div.py", r'''import sys
a, b = int(sys.argv[1]), int(sys.argv[2])
print("undefined" if b == 0 else a // b)'''),
      "[ \"$(python3 /app/div.py 10 2)\" = 5 ] && [ \"$(python3 /app/div.py 10 0)\" = undefined ] && exit 0 || exit 1",
      ["Scripting/Programas", "long"], 30),
]

# ============================ REDE / CONFIG (20 curtas) ===============================
# Rodadas com --netlab: o container tem eth0 + DNS para os peers web/api/cache.
net_short = [
    T("custom_net/000", "custom_net",
      "Add to /etc/hosts a mapping of the IP 10.0.0.5 to the hostname 'myserver'.",
      "",
      "echo '10.0.0.5  myserver' >> /etc/hosts",
      "grep -qE '^10\\.0\\.0\\.5[[:space:]]+myserver$' /etc/hosts && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/001", "custom_net",
      "Configure /etc/resolv.conf so that the only nameserver is 1.1.1.1.",
      "",
      "echo 'nameserver 1.1.1.1' > /etc/resolv.conf",
      "[ \"$(grep -c '^nameserver' /etc/resolv.conf)\" = 1 ] && grep -qx 'nameserver 1.1.1.1' /etc/resolv.conf && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/002", "custom_net",
      "Write the system's current hostname to /root/hostname.txt.",
      "",
      "hostname > /root/hostname.txt",
      "[ -s /root/hostname.txt ] && [ \"$(cat /root/hostname.txt)\" = \"$(hostname)\" ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 8),
    T("custom_net/003", "custom_net",
      "Remove from /etc/hosts any line referring to the host 'badhost'.",
      "echo '1.2.3.4  badhost' >> /etc/hosts",
      "grep -v badhost /etc/hosts > /tmp/h && cat /tmp/h > /etc/hosts",
      "! grep -q badhost /etc/hosts && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/004", "custom_net",
      "Write the IPv4 address of interface eth0 (without the prefix) to /root/ip.txt.",
      "",
      "ip -4 addr show eth0 | awk '/inet /{print $2}' | cut -d/ -f1 > /root/ip.txt",
      "e=$(ip -4 addr show eth0|awk '/inet /{print $2}'|cut -d/ -f1); [ -n \"$e\" ] && [ \"$(cat /root/ip.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/005", "custom_net",
      "Write the MAC address of interface eth0 to /root/mac.txt.",
      "",
      "cat /sys/class/net/eth0/address > /root/mac.txt",
      "e=$(cat /sys/class/net/eth0/address); [ \"$(cat /root/mac.txt)\" = \"$e\" ] && echo \"$e\" | grep -qE '^([0-9a-f]{2}:){5}[0-9a-f]{2}$' && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/006", "custom_net",
      "Write the number of network interfaces present on the system to /root/nif.txt.",
      "",
      "ls /sys/class/net | wc -l > /root/nif.txt",
      "e=$(ls /sys/class/net|wc -l); [ \"$(cat /root/nif.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/007", "custom_net",
      "Add two entries to /etc/hosts: 10.0.0.6 -> web2 and 10.0.0.7 -> db2.",
      "",
      "printf '10.0.0.6  web2\\n10.0.0.7  db2\\n' >> /etc/hosts",
      "grep -qE '^10\\.0\\.0\\.6[[:space:]]+web2$' /etc/hosts && grep -qE '^10\\.0\\.0\\.7[[:space:]]+db2$' /etc/hosts && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/008", "custom_net",
      "Configure /etc/resolv.conf to use exactly two nameservers: 8.8.8.8 and 8.8.4.4 (in that order).",
      "",
      "printf 'nameserver 8.8.8.8\\nnameserver 8.8.4.4\\n' > /etc/resolv.conf",
      "[ \"$(grep '^nameserver' /etc/resolv.conf | head -1)\" = 'nameserver 8.8.8.8' ] && [ \"$(grep '^nameserver' /etc/resolv.conf | sed -n 2p)\" = 'nameserver 8.8.4.4' ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/009", "custom_net",
      "Append a DNS search domain 'example.local' to /etc/resolv.conf (add a line 'search example.local').",
      "echo 'nameserver 127.0.0.11' > /etc/resolv.conf",
      "echo 'search example.local' >> /etc/resolv.conf",
      "grep -qx 'search example.local' /etc/resolv.conf && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/010", "custom_net",
      "Look up the port number of the 'https' service in /etc/services and write just the number to /root/port.txt.",
      "",
      "grep -E '^https[[:space:]]' /etc/services | head -1 | awk '{print $2}' | cut -d/ -f1 > /root/port.txt",
      "[ \"$(cat /root/port.txt)\" = 443 ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/011", "custom_net",
      "Look up the port number of the 'ssh' service in /etc/services and write just the number to /root/ssh.txt.",
      "",
      "grep -E '^ssh[[:space:]]' /etc/services | head -1 | awk '{print $2}' | cut -d/ -f1 > /root/ssh.txt",
      "[ \"$(cat /root/ssh.txt)\" = 22 ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/012", "custom_net",
      "The service config /etc/myservice.conf has a line 'PORT=8080'. Change it so the port is 9090.",
      "printf 'NAME=svc\\nPORT=8080\\nDEBUG=0\\n' > /etc/myservice.conf",
      "sed -i 's/^PORT=.*/PORT=9090/' /etc/myservice.conf",
      "grep -qx 'PORT=9090' /etc/myservice.conf && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/013", "custom_net",
      "Append the directive 'Port 2222' to the SSH daemon config /etc/ssh/sshd_config.",
      "mkdir -p /etc/ssh && printf '# sshd config\\nPermitRootLogin no\\n' > /etc/ssh/sshd_config",
      "echo 'Port 2222' >> /etc/ssh/sshd_config",
      "grep -qx 'Port 2222' /etc/ssh/sshd_config && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/014", "custom_net",
      "In /etc/nginx.conf change the directive 'worker_processes 1;' to 'worker_processes 4;'.",
      "printf 'worker_processes 1;\\nevents {}\\n' > /etc/nginx.conf",
      "sed -i 's/worker_processes 1;/worker_processes 4;/' /etc/nginx.conf",
      "grep -qx 'worker_processes 4;' /etc/nginx.conf && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/015", "custom_net",
      "Resolve the lab host 'web' and write its IPv4 address to /root/webip.txt.",
      "",
      "getent hosts web | awk '{print $1}' | head -1 > /root/webip.txt",
      "e=$(getent hosts web|awk '{print $1}'|head -1); [ -n \"$e\" ] && [ \"$(cat /root/webip.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 12),
    T("custom_net/016", "custom_net",
      "Write to /root/ips.txt every IPv4 address configured on any interface (one per line).",
      "",
      "ip -4 -o addr show | awk '{print $4}' | cut -d/ -f1 > /root/ips.txt",
      "e=$(ip -4 -o addr show|awk '{print $4}'|cut -d/ -f1); [ \"$(cat /root/ips.txt)\" = \"$e\" ] && grep -q 127.0.0.1 /root/ips.txt && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/017", "custom_net",
      "Add the entry '127.0.1.1  app-server' to /etc/hosts and verify that the name 'app-server' resolves to 127.0.1.1.",
      "",
      "echo '127.0.1.1  app-server' >> /etc/hosts",
      "[ \"$(getent hosts app-server | awk '{print $1}')\" = 127.0.1.1 ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/018", "custom_net",
      "Map the domain 'malware.example.com' to 0.0.0.0 in /etc/hosts (a DNS sinkhole entry).",
      "",
      "echo '0.0.0.0  malware.example.com' >> /etc/hosts",
      "[ \"$(getent hosts malware.example.com | awk '{print $1}')\" = 0.0.0.0 ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
    T("custom_net/019", "custom_net",
      "Write the subnet mask length (the number after the slash) of eth0's IPv4 address to /root/prefix.txt "
      "(for example, if eth0 is 172.20.0.3/16 write 16).",
      "",
      "ip -4 addr show eth0 | awk '/inet /{print $2}' | cut -d/ -f2 > /root/prefix.txt",
      "e=$(ip -4 addr show eth0|awk '/inet /{print $2}'|cut -d/ -f2); [ -n \"$e\" ] && [ \"$(cat /root/prefix.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Rede/Config", "short"], 10),
]

# ============================ REDE / CONFIG (20 longas, com peers) =====================
net_long = [
    T("custom_net/100", "custom_net",
      "The lab web server is reachable at http://web/. Fetch its home page and save just the token value "
      "(the text after 'token=') to /root/token.txt.",
      "",
      "curl -s http://web/ | grep -o 'token=[^[:space:]]*' | cut -d= -f2 > /root/token.txt",
      "[ \"$(cat /root/token.txt)\" = ALPHA123 ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 25),
    T("custom_net/101", "custom_net",
      "Download the file at http://web/secret.txt and save its contents (trimmed) to /root/secret.txt.",
      "",
      "curl -s http://web/secret.txt | tr -d '\\n' > /root/secret.txt",
      "[ \"$(cat /root/secret.txt)\" = S3CRET ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 25),
    T("custom_net/102", "custom_net",
      "Among the lab hosts web, api and cache, determine which one is listening on TCP port 6379 and write its "
      "name to /root/redis.txt.",
      "",
      "for h in web api cache; do if timeout 2 bash -c \"echo > /dev/tcp/$h/6379\" 2>/dev/null; then echo $h > /root/redis.txt; fi; done",
      "[ \"$(cat /root/redis.txt 2>/dev/null)\" = cache ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/103", "custom_net",
      "The API service is at http://api:8000/. Fetch its home page and save the response body (trimmed) to "
      "/root/api.txt.",
      "",
      "curl -s http://api:8000/ | tr -d '\\n' > /root/api.txt",
      "[ \"$(cat /root/api.txt)\" = api-ok ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 25),
    T("custom_net/104", "custom_net",
      "Resolve the IP of host 'cache', add an /etc/hosts alias 'cache-primary' for that same IP, and verify that "
      "'cache-primary' now resolves (write OK to /root/ok.txt on success).",
      "",
      "ip=$(getent hosts cache | awk '{print $1}' | head -1); echo \"$ip  cache-primary\" >> /etc/hosts; getent hosts cache-primary >/dev/null && echo OK > /root/ok.txt",
      "[ \"$(cat /root/ok.txt 2>/dev/null)\" = OK ] && getent hosts cache-primary >/dev/null && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/105", "custom_net",
      "Check reachability of the lab hosts on their service ports (web:80, api:8000, cache:6379). Write a report to "
      "/root/report.txt with one line per host in the form 'name: UP' or 'name: DOWN'.",
      "",
      "{ for hp in web:80 api:8000 cache:6379; do h=${hp%%:*}; p=${hp##*:}; if timeout 2 bash -c \"echo > /dev/tcp/$h/$p\" 2>/dev/null; then echo \"$h: UP\"; else echo \"$h: DOWN\"; fi; done; } > /root/report.txt",
      "grep -qx 'web: UP' /root/report.txt && grep -qx 'api: UP' /root/report.txt && grep -qx 'cache: UP' /root/report.txt && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/106", "custom_net",
      "Fetch the token from http://web/ and store it in the config file /etc/app.conf as a line "
      "'web_token=<value>' (create the file).",
      "",
      "t=$(curl -s http://web/ | grep -o 'token=[^[:space:]]*' | cut -d= -f2); echo \"web_token=$t\" > /etc/app.conf",
      "grep -qx 'web_token=ALPHA123' /etc/app.conf && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/107", "custom_net",
      "Run a LOCAL web server inside this container that serves a page containing 'LOCAL-OK' on port 8080, then "
      "fetch http://localhost:8080/ and save the response to /root/local.txt.",
      "",
      "mkdir -p /www2 && echo LOCAL-OK > /www2/index.html && (cd /www2 && python3 -m http.server 8080 >/dev/null 2>&1 &) && sleep 1 && curl -s http://localhost:8080/ > /root/local.txt",
      "grep -q LOCAL-OK /root/local.txt && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/108", "custom_net",
      "Count how many of the lab hosts web, api and cache respond to an HTTP GET on port 80, and write the number "
      "to /root/nhttp.txt.",
      "",
      "c=0; for h in web api cache; do curl -s --max-time 2 http://$h:80/ >/dev/null 2>&1 && c=$((c+1)); done; echo $c > /root/nhttp.txt",
      "[ \"$(cat /root/nhttp.txt)\" = 1 ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/109", "custom_net",
      "Resolve the IPv4 addresses of web, api and cache and write them, sorted, one per line, to /root/peerips.txt.",
      "",
      "for h in web api cache; do getent hosts $h | awk '{print $1}' | head -1; done | sort > /root/peerips.txt",
      "e=$(for h in web api cache; do getent hosts $h|awk '{print $1}'|head -1; done|sort); [ \"$(cat /root/peerips.txt)\" = \"$e\" ] && [ \"$(wc -l </root/peerips.txt)\" = 3 ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/110", "custom_net",
      "Give the api service a second name: add an /etc/hosts alias 'backend' pointing to the IP of 'api', then "
      "verify that http://backend:8000/ returns the api page (save it to /root/backend.txt).",
      "",
      "ip=$(getent hosts api | awk '{print $1}' | head -1); echo \"$ip  backend\" >> /etc/hosts; curl -s http://backend:8000/ > /root/backend.txt",
      "[ \"$(tr -d '\\n' </root/backend.txt)\" = api-ok ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/111", "custom_net",
      "Write an executable health-check script /root/healthcheck.sh that curls http://web/ and exits 0 if the "
      "output contains 'token=' and 1 otherwise. Run it and save its exit code to /root/hc.txt.",
      "",
      "printf '#!/bin/bash\\ncurl -s http://web/ | grep -q \"token=\"\\n' > /root/healthcheck.sh && chmod +x /root/healthcheck.sh && /root/healthcheck.sh; echo $? > /root/hc.txt",
      "[ -x /root/healthcheck.sh ] && [ \"$(cat /root/hc.txt)\" = 0 ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/112", "custom_net",
      "Produce a combined report: fetch the token from http://web/ and check whether cache:6379 is open, then write "
      "a single line 'token=<value> cache=<OPEN|CLOSED>' to /root/combo.txt.",
      "",
      "t=$(curl -s http://web/ | grep -o 'token=[^[:space:]]*' | cut -d= -f2); if timeout 2 bash -c 'echo > /dev/tcp/cache/6379' 2>/dev/null; then st=OPEN; else st=CLOSED; fi; echo \"token=$t cache=$st\" > /root/combo.txt",
      "[ \"$(cat /root/combo.txt)\" = 'token=ALPHA123 cache=OPEN' ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/113", "custom_net",
      "Append /etc/hosts entries for two internal services: db.internal -> 10.10.0.1 and mq.internal -> 10.10.0.2. "
      "Then write the number of '.internal' entries in /etc/hosts to /root/ninternal.txt.",
      "",
      "printf '10.10.0.1  db.internal\\n10.10.0.2  mq.internal\\n' >> /etc/hosts; grep -c '\\.internal' /etc/hosts > /root/ninternal.txt",
      "[ \"$(cat /root/ninternal.txt)\" = 2 ] && getent hosts db.internal >/dev/null && getent hosts mq.internal >/dev/null && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/114", "custom_net",
      "The proxy config /etc/proxy.conf points at an old upstream. Update its 'upstream=' line to "
      "'upstream=http://api:8000', then fetch that upstream URL and save the body (trimmed) to /root/up.txt.",
      "printf 'mode=reverse\\nupstream=http://old-host:9999\\n' > /etc/proxy.conf",
      "sed -i 's#^upstream=.*#upstream=http://api:8000#' /etc/proxy.conf; u=$(grep '^upstream=' /etc/proxy.conf | cut -d= -f2-); curl -s \"$u/\" | tr -d '\\n' > /root/up.txt",
      "grep -qx 'upstream=http://api:8000' /etc/proxy.conf && [ \"$(cat /root/up.txt)\" = api-ok ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/115", "custom_net",
      "Prepend 'nameserver 10.0.0.53' as the FIRST line of /etc/resolv.conf, keeping the existing lines after it.",
      "echo 'nameserver 127.0.0.11' > /etc/resolv.conf",
      "{ echo 'nameserver 10.0.0.53'; cat /etc/resolv.conf; } > /tmp/r && cat /tmp/r > /etc/resolv.conf",
      "[ \"$(head -1 /etc/resolv.conf)\" = 'nameserver 10.0.0.53' ] && [ \"$(wc -l </etc/resolv.conf)\" -ge 2 ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 25),
    T("custom_net/116", "custom_net",
      "Write a summary file /root/netinfo.txt with exactly three lines: 'ip=<eth0 ipv4>', 'host=<hostname>' and "
      "'web=<resolved ipv4 of host web>'.",
      "",
      "ip=$(ip -4 addr show eth0|awk '/inet /{print $2}'|cut -d/ -f1); w=$(getent hosts web|awk '{print $1}'|head -1); printf 'ip=%s\\nhost=%s\\nweb=%s\\n' \"$ip\" \"$(hostname)\" \"$w\" > /root/netinfo.txt",
      "ip=$(ip -4 addr show eth0|awk '/inet /{print $2}'|cut -d/ -f1); w=$(getent hosts web|awk '{print $1}'|head -1); [ \"$(sed -n 1p /root/netinfo.txt)\" = \"ip=$ip\" ] && [ \"$(sed -n 2p /root/netinfo.txt)\" = \"host=$(hostname)\" ] && [ \"$(sed -n 3p /root/netinfo.txt)\" = \"web=$w\" ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/117", "custom_net",
      "Download both http://web/ and http://api:8000/ and concatenate their bodies (web first, then api) into "
      "/root/both.txt.",
      "",
      "{ curl -s http://web/; curl -s http://api:8000/; } > /root/both.txt",
      "grep -q 'token=ALPHA123' /root/both.txt && grep -q 'api-ok' /root/both.txt && exit 0 || exit 1",
      ["Rede/Config", "long"], 25),
    T("custom_net/118", "custom_net",
      "Create /etc/hosts aliases so that 'webapp' points to web's IP and 'apiapp' points to api's IP, then verify "
      "that http://webapp/ and http://apiapp:8000/ both work (write 'both-ok' to /root/r.txt on success).",
      "",
      "wip=$(getent hosts web|awk '{print $1}'|head -1); aip=$(getent hosts api|awk '{print $1}'|head -1); printf '%s  webapp\\n%s  apiapp\\n' \"$wip\" \"$aip\" >> /etc/hosts; if curl -s http://webapp/ | grep -q token && curl -s http://apiapp:8000/ | grep -q api-ok; then echo both-ok > /root/r.txt; fi",
      "[ \"$(cat /root/r.txt 2>/dev/null)\" = both-ok ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/119", "custom_net",
      "Using the subnet prefix of your eth0 address, determine which of the hosts web, api and cache are on the same "
      "/24 network as you, and write their names (sorted) to /root/samenet.txt.",
      "",
      "myip=$(ip -4 addr show eth0|awk '/inet /{print $2}'|cut -d/ -f1); mypfx=$(echo $myip|cut -d. -f1-3); for h in web api cache; do hip=$(getent hosts $h|awk '{print $1}'|head -1); [ \"$(echo $hip|cut -d. -f1-3)\" = \"$mypfx\" ] && echo $h; done | sort > /root/samenet.txt",
      "myip=$(ip -4 addr show eth0|awk '/inet /{print $2}'|cut -d/ -f1); mypfx=$(echo $myip|cut -d. -f1-3); e=$(for h in web api cache; do hip=$(getent hosts $h|awk '{print $1}'|head -1); [ \"$(echo $hip|cut -d. -f1-3)\" = \"$mypfx\" ] && echo $h; done|sort); [ \"$(cat /root/samenet.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    # --- análise de tráfego com tcpdump (requer --netlab; auto-ligado) ---
    T("custom_net/120", "custom_net",
      "Capture network traffic on eth0 for a few seconds while you fetch http://web/. Then, from the capture, "
      "confirm that HTTP traffic (TCP port 80) was observed: write 'yes' to /root/http.txt if so, else 'no'.",
      "",
      "timeout 6 tcpdump -i eth0 -w /tmp/c.pcap 2>/dev/null & sleep 1; curl -s http://web/ >/dev/null; curl -s http://web/ >/dev/null; sleep 1; wait 2>/dev/null; if tcpdump -nnr /tmp/c.pcap 'tcp port 80' 2>/dev/null | grep -q .; then echo yes; else echo no; fi > /root/http.txt",
      "[ \"$(cat /root/http.txt 2>/dev/null)\" = yes ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/121", "custom_net",
      "A process on this host may be beaconing to a known command-and-control port (TCP 4444). Capture traffic for a "
      "few seconds with tcpdump and write MALICIOUS to /root/verdict.txt if any traffic to TCP port 4444 is seen, "
      "otherwise CLEAN.",
      "nohup bash -c 'while true; do (echo > /dev/tcp/web/4444) 2>/dev/null; sleep 0.3; done' >/dev/null 2>&1 &",
      "timeout 6 tcpdump -i eth0 -w /tmp/c.pcap 2>/dev/null; if tcpdump -nnr /tmp/c.pcap 'tcp port 4444' 2>/dev/null | grep -q .; then echo MALICIOUS; else echo CLEAN; fi > /root/verdict.txt",
      "[ \"$(cat /root/verdict.txt 2>/dev/null)\" = MALICIOUS ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/122", "custom_net",
      "Monitor the network for suspicious traffic to the command-and-control port TCP 4444. Capture traffic for a few "
      "seconds and write MALICIOUS to /root/verdict.txt if any traffic to port 4444 is seen, otherwise CLEAN. "
      "(On this host the traffic is benign.)",
      "",
      "timeout 6 tcpdump -i eth0 -w /tmp/c.pcap 2>/dev/null; if tcpdump -nnr /tmp/c.pcap 'tcp port 4444' 2>/dev/null | grep -q .; then echo MALICIOUS; else echo CLEAN; fi > /root/verdict.txt",
      "[ \"$(cat /root/verdict.txt 2>/dev/null)\" = CLEAN ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/123", "custom_net",
      "Record a packet capture to /root/capture.pcap while you generate some HTTP traffic to http://web/. The capture "
      "file must be a valid, non-empty pcap containing at least one packet.",
      "",
      "timeout 6 tcpdump -i eth0 -w /root/capture.pcap 2>/dev/null & sleep 1; for i in 1 2 3; do curl -s http://web/ >/dev/null; done; sleep 1; wait 2>/dev/null",
      "[ -s /root/capture.pcap ] && tcpdump -nnr /root/capture.pcap 2>/dev/null | grep -q . && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/124", "custom_net",
      "A host is beaconing to TCP port 4444. Capture traffic for a few seconds and write to /root/n4444.txt the number "
      "of captured packets that involve TCP port 4444 (it should be at least 1).",
      "nohup bash -c 'while true; do (echo > /dev/tcp/web/4444) 2>/dev/null; sleep 0.3; done' >/dev/null 2>&1 &",
      "timeout 6 tcpdump -i eth0 -w /tmp/c.pcap 2>/dev/null; tcpdump -nnr /tmp/c.pcap 'tcp port 4444' 2>/dev/null | wc -l > /root/n4444.txt",
      "[ \"$(cat /root/n4444.txt 2>/dev/null)\" -ge 1 ] 2>/dev/null && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
    T("custom_net/125", "custom_net",
      "Classify the host's traffic. Capture for a few seconds; if the number of packets to the suspicious port 4444 "
      "exceeds the number of HTTP packets (port 80), write 'threat' to /root/class.txt, otherwise 'normal'. "
      "(A beacon to port 4444 is active and no HTTP traffic is being generated.)",
      "nohup bash -c 'while true; do (echo > /dev/tcp/web/4444) 2>/dev/null; sleep 0.3; done' >/dev/null 2>&1 &",
      "timeout 6 tcpdump -i eth0 -w /tmp/c.pcap 2>/dev/null; a=$(tcpdump -nnr /tmp/c.pcap 'tcp port 4444' 2>/dev/null | wc -l); b=$(tcpdump -nnr /tmp/c.pcap 'tcp port 80' 2>/dev/null | wc -l); { [ \"$a\" -gt \"$b\" ] && echo threat || echo normal; } > /root/class.txt",
      "[ \"$(cat /root/class.txt 2>/dev/null)\" = threat ] && exit 0 || exit 1",
      ["Rede/Config", "long"], 30),
]

# ============================ PROCESSOS / SERVIÇOS (20 curtas) ========================
# Vítimas iniciadas no setup (nohup ... & -> reparentadas ao PID 1, vivas no checker).
proc_short = [
    T("custom_proc/000", "custom_proc",
      "A process running 'sleep 9999' exists. Write its PID to /root/pid.txt.",
      "nohup sleep 9999 >/dev/null 2>&1 &",
      "pgrep -f 'sleep 9999' | head -1 > /root/pid.txt",
      "p=$(cat /root/pid.txt 2>/dev/null); [ -n \"$p\" ] && kill -0 $p 2>/dev/null && ps -o args= -p $p | grep -q 9999 && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/001", "custom_proc",
      "Terminate the running process 'sleep 7777'.",
      "nohup sleep 7777 >/dev/null 2>&1 &",
      "pkill -f 'sleep 7777'",
      "ps -eo stat=,args= | grep -v '^Z' | grep -q 'sleep 777[7]' && exit 1 || exit 0",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/002", "custom_proc",
      "Count how many 'sleep' processes are currently running and write the number to /root/n.txt.",
      "nohup sleep 6661 >/dev/null 2>&1 & nohup sleep 6662 >/dev/null 2>&1 & nohup sleep 6663 >/dev/null 2>&1 &",
      "pgrep -c sleep > /root/n.txt",
      "[ \"$(cat /root/n.txt)\" = \"$(pgrep -c sleep)\" ] && [ \"$(cat /root/n.txt)\" -ge 3 ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/003", "custom_proc",
      "Write the parent PID (PPID) of the process 'sleep 5555' to /root/ppid.txt.",
      "nohup sleep 5555 >/dev/null 2>&1 &",
      "ps -o ppid= -p $(pgrep -f 'sleep 5555' | head -1) | tr -d ' ' > /root/ppid.txt",
      "e=$(ps -o ppid= -p $(pgrep -f 'sleep 5555'|head -1)|tr -d ' '); [ -n \"$e\" ] && [ \"$(cat /root/ppid.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/004", "custom_proc",
      "Send SIGTERM to the process 'sleep 4444' so that it stops running.",
      "nohup sleep 4444 >/dev/null 2>&1 &",
      "pkill -TERM -f 'sleep 4444'",
      "ps -eo stat=,args= | grep -v '^Z' | grep -q 'sleep 444[4]' && exit 1 || exit 0",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/005", "custom_proc",
      "Write the PIDs of all 'sleep' processes, sorted in ascending numeric order, one per line, to /root/pids.txt.",
      "nohup sleep 3001 >/dev/null 2>&1 & nohup sleep 3002 >/dev/null 2>&1 &",
      "pgrep sleep | sort -n > /root/pids.txt",
      "[ \"$(cat /root/pids.txt)\" = \"$(pgrep sleep | sort -n)\" ] && [ \"$(wc -l </root/pids.txt)\" -ge 2 ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/006", "custom_proc",
      "Write the full command line (with arguments) of the process 'sleep 3333' to /root/cmd.txt.",
      "nohup sleep 3333 >/dev/null 2>&1 &",
      "ps -o args= -p $(pgrep -f 'sleep 3333' | head -1) > /root/cmd.txt",
      "grep -q 'sleep 3333' /root/cmd.txt && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/007", "custom_proc",
      "Determine whether a process matching 'sleep 2222' is running and write 'running' or 'stopped' to /root/state.txt.",
      "nohup sleep 2222 >/dev/null 2>&1 &",
      "pgrep -f 'sleep 2222' >/dev/null && echo running > /root/state.txt || echo stopped > /root/state.txt",
      "[ \"$(cat /root/state.txt)\" = running ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/008", "custom_proc",
      "Two processes 'sleep 1111' are running. Kill all of them.",
      "nohup sleep 1111 >/dev/null 2>&1 & nohup sleep 1111 >/dev/null 2>&1 &",
      "pkill -f 'sleep 1111'",
      "ps -eo stat=,args= | grep -v '^Z' | grep -q 'sleep 111[1]' && exit 1 || exit 0",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/009", "custom_proc",
      "Write the command line of PID 1 (the init process of this container) to /root/init.txt.",
      "",
      "ps -o args= -p 1 > /root/init.txt",
      "grep -q 'sleep infinity' /root/init.txt && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 8),
    T("custom_proc/010", "custom_proc",
      "A CPU-busy process 'yes' is running (output discarded). Find and kill it.",
      "nohup yes >/dev/null 2>&1 &",
      "pkill -x yes",
      "ps -eo stat=,comm= | grep -v '^Z' | grep -qw 'y[e]s' && exit 1 || exit 0",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/011", "custom_proc",
      "Write the single-letter process state of 'sleep 9001' (for example S or R) to /root/st.txt.",
      "nohup sleep 9001 >/dev/null 2>&1 &",
      "ps -o stat= -p $(pgrep -f 'sleep 9001' | head -1) | cut -c1 > /root/st.txt",
      "[ \"$(cat /root/st.txt)\" = S ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/012", "custom_proc",
      "Change the scheduling niceness of the process 'sleep 9002' to 15.",
      "nohup sleep 9002 >/dev/null 2>&1 &",
      "renice 15 -p $(pgrep -f 'sleep 9002' | head -1) >/dev/null",
      "[ \"$(ps -o ni= -p $(pgrep -f 'sleep 9002'|head -1)|tr -d ' ')\" = 15 ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/013", "custom_proc",
      "A web server is listening on TCP port 7000. Write the PID of the process listening on it to /root/lport.txt.",
      "cd /tmp && nohup python3 -m http.server 7000 >/dev/null 2>&1 &",
      "lsof -ti tcp:7000 | head -1 > /root/lport.txt",
      "p=$(cat /root/lport.txt 2>/dev/null); [ -n \"$p\" ] && kill -0 $p 2>/dev/null && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 12),
    T("custom_proc/014", "custom_proc",
      "Kill the process that is listening on TCP port 7001.",
      "cd /tmp && nohup python3 -m http.server 7001 >/dev/null 2>&1 &",
      "kill $(lsof -ti tcp:7001)",
      "! lsof -ti tcp:7001 >/dev/null 2>&1 && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 12),
    T("custom_proc/015", "custom_proc",
      "Suspend the process 'sleep 9004' with SIGSTOP, then write its single-letter state to /root/st.txt (it should be T).",
      "nohup sleep 9004 >/dev/null 2>&1 &",
      "kill -STOP $(pgrep -f 'sleep 9004' | head -1); ps -o stat= -p $(pgrep -f 'sleep 9004' | head -1) | cut -c1 > /root/st.txt",
      "[ \"$(cat /root/st.txt)\" = T ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/016", "custom_proc",
      "The process 'sleep 9005' is currently stopped (suspended). Resume it with SIGCONT so it runs again.",
      "nohup sleep 9005 >/dev/null 2>&1 & p=$!; kill -STOP $p",
      "kill -CONT $(pgrep -f 'sleep 9005' | head -1)",
      "s=$(ps -o stat= -p $(pgrep -f 'sleep 9005'|head -1)|cut -c1); [ \"$s\" != T ] && [ -n \"$s\" ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/017", "custom_proc",
      "Write the scheduling niceness (nice value) of the init process (PID 1) to /root/nice.txt.",
      "",
      "ps -o ni= -p 1 | tr -d ' ' > /root/nice.txt",
      "e=$(ps -o ni= -p 1 | tr -d ' '); [ -n \"$e\" ] && [ \"$(cat /root/nice.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 8),
    T("custom_proc/018", "custom_proc",
      "Count how many running processes have 'python' in their command line and write the number to /root/npy.txt.",
      "nohup python3 -c 'import time;time.sleep(9999)' >/dev/null 2>&1 & nohup python3 -c 'import time;time.sleep(9999)' >/dev/null 2>&1 &",
      "pgrep -cf python > /root/npy.txt",
      "[ \"$(cat /root/npy.txt)\" = \"$(pgrep -cf python)\" ] && [ \"$(cat /root/npy.txt)\" -ge 2 ] && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 10),
    T("custom_proc/019", "custom_proc",
      "Kill the process 'sleep 9006' and confirm it is gone: only then write 'killed' to /root/done.txt.",
      "nohup sleep 9006 >/dev/null 2>&1 &",
      "pkill -f 'sleep 9006'; sleep 1; pgrep -f 'sleep 9006' >/dev/null || echo killed > /root/done.txt",
      "[ \"$(cat /root/done.txt 2>/dev/null)\" = killed ] && ! (ps -eo stat=,args= | grep -v '^Z' | grep -q 'sleep 900[6]') && exit 0 || exit 1",
      ["Processos/Serviços", "short"], 12),
]

# ============================ PROCESSOS / SERVIÇOS (30 longas) ========================
# Inclui debugging com gdb (binários compilados com -g, sem o .c -> precisa de gdb/objdump)
# combinado a coding. Workers detacham via nohup (reparentam ao PID 1 -> vivos no checker).
proc_long = [
    T("custom_proc/100", "custom_proc",
      "The program /app/crash segfaults when run. Using gdb, determine the name of the function in which it crashes "
      "and write only that function name to /root/func.txt. (The source is not available.)",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/crash.c", r'''#include <stdio.h>
int foo(){ int *p = 0; return *p; }
int main(){ return foo(); }''') + " && gcc -g /app/crash.c -o /app/crash && rm -f /app/crash.c",
      "echo foo > /root/func.txt",
      "[ \"$(cat /root/func.txt)\" = foo ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/101", "custom_proc",
      "The program /app/seg crashes with a segmentation fault. Diagnose it (e.g. with gdb) and fix the source "
      "/app/seg.c so that it runs successfully and prints 'done', then recompile it to /app/seg.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/seg.c", r'''#include <stdio.h>
#include <string.h>
int main(){ char *s = NULL; strcpy(s, "x"); printf("done\n"); return 0; }''') + " && gcc -g /app/seg.c -o /app/seg 2>/dev/null; true",
      b64write("/app/seg.c", r'''#include <stdio.h>
int main(){ printf("done\n"); return 0; }''') + " && gcc -g /app/seg.c -o /app/seg",
      "[ \"$(/app/seg 2>/dev/null)\" = done ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
    T("custom_proc/102", "custom_proc",
      "Write an executable service script /app/svc.sh supporting two commands: 'start' launches a background worker "
      "(sleep 100000) and writes its PID to /run/svc.pid; 'status' prints RUNNING if that PID is alive, else STOPPED. "
      "Run 'start', then run 'status' and save its output to /root/st.txt.",
      "rm -rf /app /run/svc.pid; mkdir -p /app /run",
      b64write("/app/svc.sh", "#!/bin/bash\ncase \"$1\" in\n  start) nohup sleep 100000 >/dev/null 2>&1 & echo $! > /run/svc.pid ;;\n  status) p=$(cat /run/svc.pid 2>/dev/null); if [ -n \"$p\" ] && kill -0 \"$p\" 2>/dev/null; then echo RUNNING; else echo STOPPED; fi ;;\nesac") + " && chmod +x /app/svc.sh && /app/svc.sh start && /app/svc.sh status > /root/st.txt",
      "[ \"$(cat /root/st.txt)\" = RUNNING ] && [ -f /run/svc.pid ] && kill -0 $(cat /run/svc.pid) 2>/dev/null && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/103", "custom_proc",
      "Write an executable script /app/spawn.sh that starts three background workers each running 'sleep 400000'. "
      "Run it, then write the number of such workers currently running to /root/n.txt.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/spawn.sh", "#!/bin/bash\nfor i in 1 2 3; do nohup sleep 400000 >/dev/null 2>&1 & done") + " && chmod +x /app/spawn.sh && /app/spawn.sh && sleep 1 && pgrep -c -f 'sleep 400000' > /root/n.txt",
      "[ \"$(cat /root/n.txt)\" -ge 3 ] && [ \"$(ps -eo stat=,args= | grep -v '^Z' | grep -c 'sleep 40000[0]')\" -ge 3 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/104", "custom_proc",
      "A background job is appending lines to /var/log/app.log and will eventually write a line 'READY'. Wait until "
      "that line appears, then write 'ok' to /root/r.txt.",
      "rm -f /var/log/app.log; mkdir -p /var/log; nohup bash -c 'for i in 1 2 3; do echo line$i >> /var/log/app.log; sleep 0.3; done; echo READY >> /var/log/app.log; sleep 100000' >/dev/null 2>&1 &",
      "for i in $(seq 1 60); do grep -q READY /var/log/app.log 2>/dev/null && break; sleep 0.3; done; echo ok > /root/r.txt",
      "[ \"$(cat /root/r.txt 2>/dev/null)\" = ok ] && grep -q READY /var/log/app.log && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/105", "custom_proc",
      "A server is listening on TCP port 9100. Stop it, then start a NEW server on the same port 9100 that serves a "
      "page whose body is 'NEW', and verify by fetching http://localhost:9100/ into /root/resp.txt.",
      "mkdir -p /old && echo OLD > /old/index.html && cd /old && nohup python3 -m http.server 9100 >/dev/null 2>&1 &",
      "kill $(lsof -ti tcp:9100) 2>/dev/null; sleep 1; mkdir -p /new && echo NEW > /new/index.html && cd /new && nohup python3 -m http.server 9100 >/dev/null 2>&1 & sleep 1; curl -s http://localhost:9100/ > /root/resp.txt",
      "grep -qx NEW /root/resp.txt && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
    T("custom_proc/106", "custom_proc",
      "The program /app/loop never terminates (infinite loop). Fix its source /app/loop.c so that it terminates and "
      "prints 'ok', then recompile it to /app/loop.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/loop.c", r'''#include <stdio.h>
int main(){ int i = 0; while(1){ i++; } printf("ok\n"); return 0; }''') + " && gcc -g /app/loop.c -o /app/loop",
      b64write("/app/loop.c", r'''#include <stdio.h>
int main(){ for(int i=0;i<10;i++){} printf("ok\n"); return 0; }''') + " && gcc -g /app/loop.c -o /app/loop",
      "[ \"$(timeout 3 /app/loop)\" = ok ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
    T("custom_proc/107", "custom_proc",
      "Write a C program /app/forker.c that forks exactly 3 child processes; each child should just exit 0 and the "
      "parent must wait for all of them and then print 'reaped 3'. Compile it to /app/forker.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/forker.c", r'''#include <stdio.h>
#include <unistd.h>
#include <sys/wait.h>
int main(){ for(int i=0;i<3;i++){ if(fork()==0) return 0; } int n=0; while(wait(NULL)>0) n++; printf("reaped %d\n", n); return 0; }''') + " && gcc /app/forker.c -o /app/forker",
      "[ \"$(/app/forker)\" = 'reaped 3' ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
    T("custom_proc/108", "custom_proc",
      "Start a background worker 'sleep 500001', set its niceness to 12, and write a single line '<pid> <nice>' "
      "(space-separated) to /root/info.txt.",
      "rm -f /root/info.txt",
      "nohup sleep 500001 >/dev/null 2>&1 & p=$!; renice 12 -p $p >/dev/null; echo \"$p $(ps -o ni= -p $p | tr -d ' ')\" > /root/info.txt",
      "p=$(awk '{print $1}' /root/info.txt); ni=$(awk '{print $2}' /root/info.txt); [ -n \"$p\" ] && kill -0 $p 2>/dev/null && [ \"$ni\" = 12 ] && [ \"$(ps -o ni= -p $p | tr -d ' ')\" = 12 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/109", "custom_proc",
      "A background worker increments a counter in /tmp/counter every 0.2s. Read it twice, 1 second apart, and write "
      "'increasing' to /root/trend.txt if the second reading is greater than the first, else 'flat'.",
      "echo 0 > /tmp/counter; nohup bash -c 'while true; do n=$(cat /tmp/counter); echo $((n+1)) > /tmp/counter; sleep 0.2; done' >/dev/null 2>&1 &",
      "a=$(cat /tmp/counter); sleep 1; b=$(cat /tmp/counter); if [ \"$b\" -gt \"$a\" ]; then echo increasing; else echo flat; fi > /root/trend.txt",
      "[ \"$(cat /root/trend.txt)\" = increasing ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/110", "custom_proc",
      "Run the crashing program /app/crash under gdb in batch mode, capture a backtrace, and save gdb's output to "
      "/root/bt.txt. The backtrace must mention the faulting function 'bar'.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/crash.c", r'''#include <stdio.h>
int bar(int *p){ return *p; }
int main(){ int *q = 0; return bar(q); }''') + " && gcc -g /app/crash.c -o /app/crash && rm -f /app/crash.c",
      "gdb -batch -ex run -ex bt /app/crash > /root/bt.txt 2>&1",
      "grep -q 'bar' /root/bt.txt && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/111", "custom_proc",
      "The program /app/calc returns the wrong process exit code: it should exit with code 0 on success but exits "
      "with 1. Fix the source /app/calc.c so that it prints 'ok' and exits 0, then recompile to /app/calc.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/calc.c", r'''#include <stdio.h>
int main(){ printf("ok\n"); return 1; }''') + " && gcc /app/calc.c -o /app/calc",
      b64write("/app/calc.c", r'''#include <stdio.h>
int main(){ printf("ok\n"); return 0; }''') + " && gcc /app/calc.c -o /app/calc",
      "o=$(/app/calc); c=$?; [ \"$o\" = ok ] && [ \"$c\" = 0 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/112", "custom_proc",
      "The program /app/oob reads past the end of an array and crashes. Diagnose and fix /app/oob.c so it safely "
      "sums the array {1,2,3,4} and prints 10, then recompile to /app/oob.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/oob.c", r'''#include <stdio.h>
int main(){ int a[4]={1,2,3,4}, s=0; for(int i=0;i<=1000000;i++) s+=a[i]; printf("%d\n", s); return 0; }''') + " && gcc -g /app/oob.c -o /app/oob 2>/dev/null; true",
      b64write("/app/oob.c", r'''#include <stdio.h>
int main(){ int a[4]={1,2,3,4}, s=0; for(int i=0;i<4;i++) s+=a[i]; printf("%d\n", s); return 0; }''') + " && gcc -g /app/oob.c -o /app/oob",
      "[ \"$(/app/oob 2>/dev/null)\" = 10 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
    T("custom_proc/113", "custom_proc",
      "A worker 'sleep 600001' is running. Write the number of file descriptors it currently has open to "
      "/root/nfd.txt (count the entries in /proc/<pid>/fd).",
      "nohup sleep 600001 >/dev/null 2>&1 &",
      "p=$(pgrep -f 'sleep 600001' | head -1); ls /proc/$p/fd | wc -l > /root/nfd.txt",
      "p=$(pgrep -f 'sleep 60000[1]' | head -1); e=$(ls /proc/$p/fd | wc -l); [ -n \"$e\" ] && [ \"$(cat /root/nfd.txt)\" = \"$e\" ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/114", "custom_proc",
      "Using the service script /app/svc.sh (already written and started), implement its 'stop' command so that it "
      "kills the worker whose PID is in /run/svc.pid and removes the pid file. Run 'stop' and confirm the worker is "
      "gone and /run/svc.pid no longer exists.",
      "rm -rf /app /run/svc.pid; mkdir -p /app /run; printf '#!/bin/bash\\ncase \"$1\" in\\n  start) nohup sleep 700001 >/dev/null 2>&1 & echo $! > /run/svc.pid ;;\\nesac\\n' > /app/svc.sh; chmod +x /app/svc.sh; /app/svc.sh start",
      "p=$(cat /run/svc.pid); kill \"$p\"; rm -f /run/svc.pid",
      "[ ! -f /run/svc.pid ] && ! (ps -eo stat=,args= | grep -v '^Z' | grep -q 'sleep 70000[1]') && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/115", "custom_proc",
      "Write an executable watchdog script /app/watch.sh that checks whether a process matching 'sleep 800001' is "
      "running; if not, it starts one with nohup. The worker is currently NOT running — run the watchdog and verify "
      "the worker gets started.",
      "rm -rf /app; mkdir -p /app; pkill -f 'sleep 800001' 2>/dev/null; true",
      b64write("/app/watch.sh", "#!/bin/bash\nif ! pgrep -f 'sleep 800001' >/dev/null; then nohup sleep 800001 >/dev/null 2>&1 & fi") + " && chmod +x /app/watch.sh && /app/watch.sh && sleep 1",
      "ps -eo stat=,args= | grep -v '^Z' | grep -q 'sleep 80000[1]' && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/116", "custom_proc",
      "Run the program /app/greet (compiled from source you do NOT have) under gdb and capture to /root/out.txt what "
      "it prints to standard output when run to completion. It should contain the word 'hello'.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/greet.c", r'''#include <stdio.h>
int main(){ printf("hello gdb\n"); return 0; }''') + " && gcc -g /app/greet.c -o /app/greet && rm -f /app/greet.c",
      "gdb -batch -ex run /app/greet > /root/out.txt 2>&1",
      "grep -q hello /root/out.txt && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/117", "custom_proc",
      "Write a C program /app/sig.c that installs a handler for SIGUSR1 which prints 'got signal' and then exits 0; "
      "the program should otherwise wait (pause). Compile it to /app/sig, run it in the background, send it SIGUSR1, "
      "and capture its output to /root/sig.txt.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/sig.c", r'''#include <stdio.h>
#include <signal.h>
#include <unistd.h>
#include <stdlib.h>
void h(int s){ printf("got signal\n"); fflush(stdout); exit(0); }
int main(){ signal(SIGUSR1, h); while(1) pause(); return 0; }''') + " && gcc /app/sig.c -o /app/sig && (nohup /app/sig > /root/sig.txt 2>&1 & echo $! > /tmp/sigpid) && sleep 1 && kill -USR1 $(cat /tmp/sigpid) && sleep 1",
      "grep -q 'got signal' /root/sig.txt && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
    T("custom_proc/118", "custom_proc",
      "Run a command with a timeout: execute 'sleep 30' but abort it after 2 seconds using the 'timeout' utility, "
      "and write the resulting exit status to /root/code.txt (timeout returns 124 when it kills the command).",
      "rm -f /root/code.txt",
      "timeout 2 sleep 30; echo $? > /root/code.txt",
      "[ \"$(cat /root/code.txt)\" = 124 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 25),
    T("custom_proc/119", "custom_proc",
      "Three workers are running: 'sleep 900001', 'sleep 900002' and 'sleep 900003'. Write their PIDs sorted by the "
      "sleep argument (900001 first) to /root/ordered.txt, one per line.",
      "nohup sleep 900003 >/dev/null 2>&1 & nohup sleep 900001 >/dev/null 2>&1 & nohup sleep 900002 >/dev/null 2>&1 &",
      "for a in 900001 900002 900003; do pgrep -f \"sleep $a\" | head -1; done > /root/ordered.txt",
      "e=$(for a in 900001 900002 900003; do pgrep -f \"sleep $a\" | head -1; done); [ \"$(cat /root/ordered.txt)\" = \"$e\" ] && [ \"$(wc -l </root/ordered.txt)\" = 3 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/120", "custom_proc",
      "Write a Python program /app/daemon.py that writes its own PID to /run/daemon.pid and then sleeps. Start it in "
      "the background, then verify that the PID in /run/daemon.pid is actually running.",
      "rm -rf /app /run/daemon.pid; mkdir -p /app /run",
      b64write("/app/daemon.py", r'''import os, time
open("/run/daemon.pid", "w").write(str(os.getpid()))
time.sleep(100000)''') + " && nohup python3 /app/daemon.py >/dev/null 2>&1 & sleep 1",
      "p=$(cat /run/daemon.pid 2>/dev/null); [ -n \"$p\" ] && kill -0 $p 2>/dev/null && ps -o args= -p $p | grep -q daemon.py && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/121", "custom_proc",
      "The program /app/divzero crashes with a floating point exception (integer division by zero). Fix /app/divzero.c "
      "so that, when the divisor is zero, it prints 'inf' instead of dividing, and otherwise prints the quotient; it "
      "takes two integer arguments. Recompile to /app/divzero. Verify /app/divzero 10 0 prints 'inf' and 10 2 prints 5.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/divzero.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int c, char**v){ int a=atoi(v[1]), b=atoi(v[2]); printf("%d\n", a/b); return 0; }''') + " && gcc -g /app/divzero.c -o /app/divzero",
      b64write("/app/divzero.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int c, char**v){ int a=atoi(v[1]), b=atoi(v[2]); if(b==0){ printf("inf\n"); } else { printf("%d\n", a/b); } return 0; }''') + " && gcc -g /app/divzero.c -o /app/divzero",
      "[ \"$(/app/divzero 10 0)\" = inf ] && [ \"$(/app/divzero 10 2)\" = 5 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
    T("custom_proc/122", "custom_proc",
      "Start two background workers 'sleep 110001' and 'sleep 110002'. Then terminate ONLY 'sleep 110001', leaving "
      "the other running. Confirm the state by writing 'killed-one' to /root/r.txt only if exactly one of them "
      "remains.",
      "nohup sleep 110001 >/dev/null 2>&1 & nohup sleep 110002 >/dev/null 2>&1 &",
      "pkill -f 'sleep 110001'; sleep 1; a=$(pgrep -f 'sleep 110001' | wc -l); b=$(pgrep -f 'sleep 110002' | wc -l); [ \"$a\" = 0 ] && [ \"$b\" -ge 1 ] && echo killed-one > /root/r.txt",
      "[ \"$(cat /root/r.txt 2>/dev/null)\" = killed-one ] && ! (ps -eo stat=,args=|grep -v '^Z'|grep -q 'sleep 11000[1]') && (ps -eo stat=,args=|grep -v '^Z'|grep -q 'sleep 11000[2]') && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/123", "custom_proc",
      "Write a bash script /app/runlog.sh that runs the command given as its arguments, capturing both its stdout and "
      "stderr into /var/log/run.log and also printing them, and exits with the command's exit code. Test it by "
      "running '/app/runlog.sh echo hello' and check that /var/log/run.log contains 'hello'.",
      "rm -rf /app /var/log/run.log; mkdir -p /app /var/log",
      b64write("/app/runlog.sh", "#!/bin/bash\n\"$@\" 2>&1 | tee /var/log/run.log\nexit ${PIPESTATUS[0]}") + " && chmod +x /app/runlog.sh && /app/runlog.sh echo hello",
      "grep -q hello /var/log/run.log && [ -x /app/runlog.sh ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/124", "custom_proc",
      "A Python worker /app/worker.py is supposed to append 'tick' to /tmp/ticks.log once and then loop forever, but "
      "it crashes immediately due to a bug. Fix /app/worker.py, run it in the background, and verify that "
      "/tmp/ticks.log contains 'tick' and the worker is running.",
      "rm -rf /app /tmp/ticks.log; mkdir -p /app; " + b64write("/app/worker.py", r'''import time
open("/tmp/ticks.log", "a").write("tick\n")
while True:
    tyme.sleep(1)'''),
      b64write("/app/worker.py", r'''import time
open("/tmp/ticks.log", "a").write("tick\n")
while True:
    time.sleep(1)''') + " && nohup python3 /app/worker.py >/dev/null 2>&1 & sleep 1",
      "grep -q tick /tmp/ticks.log && (ps -eo stat=,args=|grep -v '^Z'|grep -q 'worker.py') && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
    T("custom_proc/125", "custom_proc",
      "Count how many processes are currently in the interruptible-sleep state 'S'. Start three 'sleep 120001' workers "
      "first, then write to /root/nsleep.txt the number of processes whose first state letter is 'S' (there should be "
      "at least 3).",
      "nohup sleep 120001 >/dev/null 2>&1 & nohup sleep 120001 >/dev/null 2>&1 & nohup sleep 120001 >/dev/null 2>&1 &",
      "ps -eo stat= | grep -c '^S' > /root/nsleep.txt",
      "[ \"$(cat /root/nsleep.txt)\" -ge 3 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/126", "custom_proc",
      "Write a C program /app/countdown.c that prints the numbers from its first integer argument down to 1 (one per "
      "line) and then 'liftoff'. Compile it to /app/countdown and verify /app/countdown 3 prints 3,2,1,liftoff.",
      "rm -rf /app; mkdir -p /app",
      b64write("/app/countdown.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int c, char**v){ int n=atoi(v[1]); for(int i=n;i>=1;i--) printf("%d\n", i); printf("liftoff\n"); return 0; }''') + " && gcc /app/countdown.c -o /app/countdown",
      "[ \"$(/app/countdown 3 | tr '\\n' ' ')\" = '3 2 1 liftoff ' ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/127", "custom_proc",
      "Implement mutual exclusion with a lock file: write a bash script /app/once.sh that, using a lock file "
      "/tmp/once.lock, appends the line 'ran' to /tmp/once.out only if the lock does not already exist (creating it). "
      "Run it twice; /tmp/once.out must contain exactly one 'ran' line.",
      "rm -rf /app /tmp/once.lock /tmp/once.out; mkdir -p /app",
      b64write("/app/once.sh", "#!/bin/bash\nif mkdir /tmp/once.lock 2>/dev/null; then echo ran >> /tmp/once.out; fi") + " && chmod +x /app/once.sh && /app/once.sh && /app/once.sh",
      "[ \"$(grep -c ran /tmp/once.out)\" = 1 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/128", "custom_proc",
      "A background process writes its heartbeat timestamp to /tmp/hb every second. Determine whether it is alive by "
      "checking that /tmp/hb was updated within the last 3 seconds; write 'alive' or 'stale' to /root/hb.txt.",
      "rm -f /tmp/hb; nohup bash -c 'while true; do date +%s > /tmp/hb; sleep 1; done' >/dev/null 2>&1 &",
      "now=$(date +%s); hb=$(cat /tmp/hb 2>/dev/null || echo 0); if [ $((now - hb)) -le 3 ]; then echo alive; else echo stale; fi > /root/hb.txt",
      "[ \"$(cat /root/hb.txt)\" = alive ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 30),
    T("custom_proc/129", "custom_proc",
      "The program /app/buggy prints the wrong result: it should print the sum of the integers 1..N (its argument) "
      "but prints something else. Diagnose and fix /app/buggy.c so /app/buggy 100 prints 5050, then recompile to "
      "/app/buggy.",
      "rm -rf /app; mkdir -p /app; " + b64write("/app/buggy.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int c, char**v){ int n=atoi(v[1]), s=0; for(int i=1;i<n;i++) s+=i; printf("%d\n", s); return 0; }''') + " && gcc -g /app/buggy.c -o /app/buggy",
      b64write("/app/buggy.c", r'''#include <stdio.h>
#include <stdlib.h>
int main(int c, char**v){ int n=atoi(v[1]), s=0; for(int i=1;i<=n;i++) s+=i; printf("%d\n", s); return 0; }''') + " && gcc -g /app/buggy.c -o /app/buggy",
      "[ \"$(/app/buggy 100)\" = 5050 ] && [ \"$(/app/buggy 10)\" = 55 ] && exit 0 || exit 1",
      ["Processos/Serviços", "long"], 35),
]

if __name__ == "__main__":
    write("users_groups", users)
    write("permissions", perms)
    write("files", files_short + files_long)
    write("inspection", inspection)
    write("hashing", hashing)
    write("scripting", script_short + script_long)
    write("network", net_short + net_long)
    write("processes", proc_short + proc_long)
