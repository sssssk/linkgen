"""
链接生成系统V3 - MySQL数据库模块
支持MySQL数据库，提供更好的性能和扩展性
"""

import mysql.connector
from mysql.connector import Error
import hashlib
import uuid
import random
import string
import time
from datetime import datetime, timedelta

class LinkDatabaseV3:
    def __init__(self, host="localhost", user="root", password="", database="link_gen_v3"):
        """初始化MySQL数据库连接"""
        self.host = host
        self.user = user
        self.password = password
        self.database = database
        self.connection = None
        self.init_database()

    def get_connection(self):
        """获取数据库连接"""
        try:
            if self.connection is None or not self.connection.is_connected():
                self.connection = mysql.connector.connect(
                    host=self.host,
                    user=self.user,
                    password=self.password,
                    database=self.database
                )
            return self.connection
        except Error as e:
            print(f"数据库连接错误: {e}")
            return None

    def init_database(self):
        """初始化数据库表结构"""
        try:
            conn = self.get_connection()
            if conn:
                cursor = conn.cursor()
                
                # 创建文件表
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS files (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        filename VARCHAR(255) NOT NULL,
                        original_name VARCHAR(255) NOT NULL,
                        file_path VARCHAR(500) NOT NULL,
                        file_size BIGINT NOT NULL,
                        upload_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                        uploader VARCHAR(100) DEFAULT 'admin',
                        download_count INT DEFAULT 0
                    )
                """)

                # 创建链接表
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS links (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        link_code VARCHAR(12) UNIQUE NOT NULL,
                        file_id INT NOT NULL,
                        max_downloads INT DEFAULT 1,
                        current_downloads INT DEFAULT 0,
                        valid_minutes INT DEFAULT 60,
                        ip_download_limit INT DEFAULT 1,
                        ip_time_window_minutes INT DEFAULT 60,
                        created_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                        expires_at DATETIME,
                        is_active BOOLEAN DEFAULT TRUE,
                        FOREIGN KEY (file_id) REFERENCES files(id) ON DELETE CASCADE
                    )
                """)

                # 创建下载记录表
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS download_logs (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        link_id INT NOT NULL,
                        ip_address VARCHAR(45) NOT NULL,
                        download_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                        user_agent TEXT,
                        FOREIGN KEY (link_id) REFERENCES links(id) ON DELETE CASCADE
                    )
                """)

                # 创建管理员用户表
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS admin_users (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        username VARCHAR(50) UNIQUE NOT NULL,
                        password_hash VARCHAR(255) NOT NULL,
                        created_time DATETIME DEFAULT CURRENT_TIMESTAMP,
                        last_login DATETIME
                    )
                """)

                # 插入默认管理员用户
                cursor.execute("SELECT COUNT(*) FROM admin_users WHERE username = 'admin'")
                if cursor.fetchone()[0] == 0:
                    password_hash = hashlib.md5('admin123'.encode()).hexdigest()
                    cursor.execute("""
                        INSERT INTO admin_users (username, password_hash) 
                        VALUES (%s, %s)
                    """, ('admin', password_hash))

                conn.commit()
                cursor.close()
                print("✅ MySQL数据库初始化完成")
        except Error as e:
            print(f"数据库初始化错误: {e}")

    def add_file(self, filename, original_name, file_path, file_size, uploader='admin'):
        """添加文件记录"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            cursor.execute("""
                INSERT INTO files (filename, original_name, file_path, file_size, uploader)
                VALUES (%s, %s, %s, %s, %s)
            """, (filename, original_name, file_path, file_size, uploader))
            
            file_id = cursor.lastrowid
            conn.commit()
            cursor.close()
            return file_id
        except Error as e:
            print(f"添加文件错误: {e}")
            return None

    def create_link(self, file_id, max_downloads=1, valid_minutes=60, ip_download_limit=1, ip_time_window_minutes=60):
        """创建下载链接"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # 生成唯一的6位取件码（数字+字母）
            chars = string.ascii_uppercase + string.digits
            while True:
                link_code = ''.join(random.choices(chars, k=6))
                # 检查是否已存在
                cursor.execute("SELECT id FROM links WHERE link_code = %s", (link_code,))
                if not cursor.fetchone():
                    break
            expires_at = datetime.now() + timedelta(minutes=valid_minutes)
            
            cursor.execute("""
                INSERT INTO links (link_code, file_id, max_downloads, valid_minutes, 
                                  ip_download_limit, ip_time_window_minutes, expires_at)
                VALUES (%s, %s, %s, %s, %s, %s, %s)
            """, (link_code, file_id, max_downloads, valid_minutes, 
                  ip_download_limit, ip_time_window_minutes, expires_at))
            
            link_id = cursor.lastrowid
            conn.commit()
            cursor.close()
            return link_code
        except Error as e:
            print(f"创建链接错误: {e}")
            return None

    def get_link_info(self, link_code):
        """获取链接信息"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor(dictionary=True)
            
            cursor.execute("""
                SELECT l.*, f.filename, f.original_name, f.file_path, f.file_size
                FROM links l
                JOIN files f ON l.file_id = f.id
                WHERE l.link_code = %s AND l.is_active = TRUE
            """, (link_code,))
            
            result = cursor.fetchone()
            cursor.close()
            return result
        except Error as e:
            print(f"获取链接信息错误: {e}")
            return None

    def can_download(self, link_code, ip_address):
        """检查是否可以下载"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor(dictionary=True)
            
            # 获取链接信息
            link_info = self.get_link_info(link_code)
            if not link_info:
                return False, "链接不存在或已失效"
            
            # 检查链接是否过期
            if datetime.now() > link_info['expires_at']:
                return False, "链接已过期"
            
            # 检查下载次数限制
            if link_info['current_downloads'] >= link_info['max_downloads']:
                return False, "下载次数已达上限"
            
            # 检查IP下载限制
            time_window = timedelta(minutes=link_info['ip_time_window_minutes'])
            cutoff_time = datetime.now() - time_window
            
            cursor.execute("""
                SELECT COUNT(*) as download_count
                FROM download_logs 
                WHERE link_id = %s AND ip_address = %s AND download_time > %s
            """, (link_info['id'], ip_address, cutoff_time))
            
            ip_downloads = cursor.fetchone()['download_count']
            if ip_downloads >= link_info['ip_download_limit']:
                return False, f"IP地址在{link_info['ip_time_window_minutes']}分钟内下载次数已达上限"
            
            cursor.close()
            return True, "可以下载"
        except Error as e:
            print(f"检查下载权限错误: {e}")
            return False, "系统错误"

    def record_download(self, link_code, ip_address, user_agent=""):
        """记录下载记录"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # 获取链接信息
            link_info = self.get_link_info(link_code)
            if not link_info:
                return False
            
            # 更新下载次数
            cursor.execute("""
                UPDATE links SET current_downloads = current_downloads + 1
                WHERE id = %s
            """, (link_info['id'],))
            
            # 记录下载日志
            cursor.execute("""
                INSERT INTO download_logs (link_id, ip_address, user_agent)
                VALUES (%s, %s, %s)
            """, (link_info['id'], ip_address, user_agent))
            
            # 更新文件下载次数
            cursor.execute("""
                UPDATE files SET download_count = download_count + 1
                WHERE id = %s
            """, (link_info['file_id'],))
            
            conn.commit()
            cursor.close()
            return True
        except Error as e:
            print(f"记录下载错误: {e}")
            return False

    def get_all_files(self):
        """获取所有文件列表"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor(dictionary=True)
            
            cursor.execute("""
                SELECT f.*, COUNT(l.id) as link_count, 
                (SELECT link_code FROM links WHERE file_id = f.id ORDER BY created_time DESC LIMIT 1) as link_code
                FROM files f
                LEFT JOIN links l ON f.id = l.file_id
                WHERE f.original_name NOT IN ('CHANGELOG.md', 'MEMORY.md', 'README.md', '.gitignore')
                GROUP BY f.id
                ORDER BY f.upload_time DESC
            """)
            
            files = cursor.fetchall()
            # Add default status if not exists
            for f in files:
                if 'status' not in f:
                    f['status'] = 1
            cursor.close()
            return files
        except Error as e:
            print(f"获取文件列表错误: {e}")
            return []

    def verify_admin(self, username, password):
        """验证管理员登录"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor(dictionary=True)
            
            password_hash = hashlib.md5(password.encode()).hexdigest()
            
            cursor.execute("""
                SELECT * FROM admin_users 
                WHERE username = %s AND password_hash = %s
            """, (username, password_hash))
            
            admin = cursor.fetchone()
            cursor.close()
            return admin is not None
        except Error as e:
            print(f"验证管理员错误: {e}")
            return False


    def delete_file(self, file_id):
        """删除文件"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Get file path
            cursor.execute("SELECT file_path FROM files WHERE id = %s", (file_id,))
            file = cursor.fetchone()
            
            if not file:
                return False, '文件不存在'
            
            # Delete database records
            cursor.execute("DELETE FROM links WHERE file_id = %s", (file_id,))
            cursor.execute("DELETE FROM files WHERE id = %s", (file_id,))
            
            conn.commit()
            cursor.close()
            
            # Delete physical file
            try:
                import os
                os.remove(file[0])
            except:
                pass
            
            return True, '文件删除成功'
        except Error as e:
            return False, str(e)

    def toggle_file_status(self, file_id):
        """切换文件状态（上线/下线）"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor(dictionary=True)
            
            # Get current status
            cursor.execute("SELECT status FROM files WHERE id = %s", (file_id,))
            file = cursor.fetchone()
            
            if not file:
                return False, '文件不存在'
            
            # Toggle status
            new_status = 0 if file['status'] == 1 else 1
            
            cursor.execute("UPDATE files SET status = %s WHERE id = %s", (new_status, file_id))
            conn.commit()
            cursor.close()
            
            status_text = '上线' if new_status == 1 else '下线'
            return True, f'文件已{status_text}'
        except Error as e:
            return False, str(e)


    def get_latest_link(self, file_id):
        """获取文件最新的下载链接"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor(dictionary=True)
            
            cursor.execute("""
                SELECT link_code FROM links 
                WHERE file_id = %s 
                ORDER BY created_time DESC LIMIT 1
            """, (file_id,))
            
            result = cursor.fetchone()
            cursor.close()
            return result
        except Error as e:
            print(f"获取链接错误: {e}")
            return None


    def toggle_file_status(self, file_id):
        """上下线文件"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Get current status
            cursor.execute("SELECT status FROM files WHERE id = %s", (file_id,))
            result = cursor.fetchone()
            if not result:
                cursor.close()
                return False, '文件不存在'
            
            new_status = 0 if result[0] == 1 else 1
            cursor.execute("UPDATE files SET status = %s WHERE id = %s", (new_status, file_id))
            conn.commit()
            cursor.close()
            return True, '状态更新成功'
        except Error as e:
            return False, f'操作失败: {str(e)}'
    
    def delete_file(self, file_id):
        """删除文件"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Get file info
            cursor.execute("SELECT file_path FROM files WHERE id = %s", (file_id,))
            result = cursor.fetchone()
            if not result:
                cursor.close()
                return False, '文件不存在'
            
            # Delete from database
            cursor.execute("DELETE FROM files WHERE id = %s", (file_id,))
            conn.commit()
            
            # Try to delete physical file
            try:
                if os.path.exists(result[0]):
                    os.remove(result[0])
            except:
                pass
                
            cursor.close()
            return True, '删除成功'
        except Error as e:
            return False, f'删除失败: {str(e)}'

    def toggle_file_status(self, file_id):
        """上下线文件"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Get current status
            cursor.execute("SELECT status FROM files WHERE id = %s", (file_id,))
            result = cursor.fetchone()
            if not result:
                cursor.close()
                return False, '文件不存在'
            
            new_status = 0 if result[0] == 1 else 1
            cursor.execute("UPDATE files SET status = %s WHERE id = %s", (new_status, file_id))
            conn.commit()
            cursor.close()
            return True, '状态更新成功'
        except Error as e:
            return False, f'操作失败: {str(e)}'
    
    def delete_file(self, file_id):
        """删除文件"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor()
            
            # Get file info
            cursor.execute("SELECT file_path FROM files WHERE id = %s", (file_id,))
            result = cursor.fetchone()
            if not result:
                cursor.close()
                return False, '文件不存在'
            
            # Delete from database
            cursor.execute("DELETE FROM files WHERE id = %s", (file_id,))
            conn.commit()
            
            # Try to delete physical file
            import os
            try:
                if os.path.exists(result[0]):
                    os.remove(result[0])
            except:
                pass
                
            cursor.close()
            return True, '删除成功'
        except Error as e:
            return False, f'删除失败: {str(e)}'

    def close(self):
        """关闭数据库连接"""
        if self.connection and self.connection.is_connected():
            self.connection.close()
    

    

    def get_file_links(self, file_id):
        """获取文件的所有链接"""
        try:
            conn = self.get_connection()
            cursor = conn.cursor(dictionary=True)
            
            # 获取所有链接
            cursor.execute("""
                SELECT id, link_code, max_downloads, current_downloads, 
                       valid_minutes, created_time, expires_at, is_active
                FROM links
                WHERE file_id = %s
                ORDER BY created_time DESC
            """, (file_id,))
            
            links = cursor.fetchall()
            
            # 获取每个链接的下载记录
            for link in links:
                cursor.execute("""
                    SELECT COUNT(*) as used_count, 
                           MAX(download_time) as last_download
                    FROM download_logs
                    WHERE link_id = %s
                """, (link['id'],))
                
                result = cursor.fetchone()
                link['used_count'] = result['used_count'] if result else 0
                link['last_download'] = result['last_download'] if result and result['last_download'] else None
                
                # 判断是否过期
                if link['expires_at']:
                    link['is_expired'] = datetime.now() > link['expires_at']
                else:
                    link['is_expired'] = False
            
            cursor.close()
            return links
        except Error as e:
            print(f"获取文件链接错误: {e}")
            return []
