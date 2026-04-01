"""
密码池管理模块
支持生成随机密码池、验证密码、删除已用密码
"""

import random
import string
import mysql.connector
from datetime import datetime

class PasswordPool:
    def __init__(self, host="localhost", user="root", password="", database="link_gen_v3"):
        self.host = host
        self.user = user
        self.password = password
        self.database = database
        self.connection = None
        self.init_table()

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
        except Exception as e:
            print(f"数据库连接错误: {e}")
            return None

    def init_table(self):
        """初始化密码池表"""
        try:
            conn = self.get_connection()
            if conn:
                cursor = conn.cursor()
                cursor.execute("""
                    CREATE TABLE IF NOT EXISTS password_pool (
                        id INT AUTO_INCREMENT PRIMARY KEY,
                        password VARCHAR(10) UNIQUE NOT NULL,
                        link_code VARCHAR(12),
                        used BOOLEAN DEFAULT FALSE,
                        used_time DATETIME,
                        created_time DATETIME DEFAULT CURRENT_TIMESTAMP
                    )
                """)
                conn.commit()
                cursor.close()
        except Exception as e:
            print(f"初始化密码池表失败: {e}")

    def generate_password(self, length=4):
        """生成随机密码（字母+数字）"""
        chars = string.ascii_uppercase + string.digits
        # 排除容易混淆的字符如0和O、1和I
        chars = chars.replace('0', '').replace('O', '').replace('1', '').replace('I', '')
        return ''.join(random.choice(chars) for _ in range(length))

    def generate_pool(self, count=100):
        """生成密码池"""
        try:
            conn = self.get_connection()
            if not conn:
                return False, "数据库连接失败"
            
            cursor = conn.cursor()
            
            # 检查现有可用密码数量
            cursor.execute("SELECT COUNT(*) FROM password_pool WHERE used = FALSE")
            existing_count = cursor.fetchone()[0]
            
            if existing_count >= count:
                return True, f"密码池已有{existing_count}个可用密码，无需生成"
            
            # 生成新密码直到达到目标数量
            generated = 0
            for _ in range(count * 2):  # 最多尝试2倍，防止无限循环
                if generated >= count - existing_count:
                    break
                pwd = self.generate_password()
                try:
                    cursor.execute(
                        "INSERT INTO password_pool (password) VALUES (%s)",
                        (pwd,)
                    )
                    generated += 1
                except:
                    continue  # 密码已存在，跳过
            
            conn.commit()
            cursor.close()
            return True, f"成功生成{generated}个密码"
        except Exception as e:
            return False, f"生成密码池失败: {str(e)}"

    def verify_and_consume(self, password, link_code=None):
        """验证密码并消费（使用后删除）"""
        try:
            conn = self.get_connection()
            if not conn:
                return False, "数据库连接失败"
            
            cursor = conn.cursor()
            
            # 查找密码
            cursor.execute(
                "SELECT id, link_code, used FROM password_pool WHERE password = %s",
                (password.upper(),)
            )
            result = cursor.fetchone()
            
            if not result:
                return False, "密码错误"
            
            pwd_id, stored_link_code, used = result
            
            if used:
                return False, "密码已被使用"
            
            # 如果指定了link_code，验证是否匹配
            if link_code and stored_link_code and stored_link_code != link_code:
                return False, "密码不匹配此链接"
            
            # 标记为已使用
            cursor.execute(
                "UPDATE password_pool SET used = TRUE, used_time = %s WHERE id = %s",
                (datetime.now(), pwd_id)
            )
            conn.commit()
            cursor.close()
            return True, "验证成功"
        except Exception as e:
            return False, f"验证失败: {str(e)}"

    def get_pool_status(self):
        """获取密码池状态"""
        try:
            conn = self.get_connection()
            if not conn:
                return None
            
            cursor = conn.cursor()
            cursor.execute("""
                SELECT 
                    COUNT(*) as total,
                    SUM(CASE WHEN used = FALSE THEN 1 ELSE 0 END) as available,
                    SUM(CASE WHEN used = TRUE THEN 1 ELSE 0 END) as used
                FROM password_pool
            """)
            result = cursor.fetchone()
            cursor.close()
            return {
                'total': result[0] or 0,
                'available': result[1] or 0,
                'used': result[2] or 0
            }
        except:
            return None

    def clear_used(self):
        """清除已使用的密码"""
        try:
            conn = self.get_connection()
            if not conn:
                return False
            
            cursor = conn.cursor()
            cursor.execute("DELETE FROM password_pool WHERE used = TRUE")
            conn.commit()
            deleted = cursor.rowcount
            cursor.close()
            return True, f"已删除{deleted}个已用密码"
        except Exception as e:
            return False, str(e)

    def get_password_list(self, limit=50):
        """获取密码列表（显示前N个）"""
        try:
            conn = self.get_connection()
            if not conn:
                return None
            
            cursor = conn.cursor(dictionary=True)
            cursor.execute("""
                SELECT password, used, used_time 
                FROM password_pool 
                ORDER BY created_time DESC 
                LIMIT %s
            """, (limit,))
            results = cursor.fetchall()
            cursor.close()
            return results
        except Exception as e:
            print(f"获取密码列表失败: {e}")
            return None

# 测试
if __name__ == '__main__':
    pool = PasswordPool()
    print("生成密码池...")
    success, msg = pool.generate_pool(100)
    print(msg)
    status = pool.get_pool_status()
    print(f"密码池状态: {status}")
