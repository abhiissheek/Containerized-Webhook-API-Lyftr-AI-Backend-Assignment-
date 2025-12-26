"""Database operations for messages."""
import sqlite3
from typing import List, Optional, Dict, Any
from app.models import get_db_connection


class MessageStorage:
    """Storage operations for messages."""
    
    @staticmethod
    def insert_message(
        message_id: str,
        from_msisdn: str,
        to_msisdn: str,
        ts: str,
        text: Optional[str],
    ) -> tuple[bool, bool]:
        """
        Insert a message into the database.
        
        Returns:
            (success, is_duplicate) tuple
        """
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            from datetime import datetime
            created_at = datetime.utcnow().isoformat() + "Z"
            cursor.execute("""
                INSERT INTO messages (message_id, from_msisdn, to_msisdn, ts, text, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (message_id, from_msisdn, to_msisdn, ts, text, created_at))
            conn.commit()
            return True, False
        except sqlite3.IntegrityError:
            # Duplicate message_id
            conn.rollback()
            return True, True
        except Exception as e:
            conn.rollback()
            raise e
        finally:
            conn.close()
    
    @staticmethod
    def get_messages(
        limit: int = 50,
        offset: int = 0,
        from_msisdn: Optional[str] = None,
        since: Optional[str] = None,
        q: Optional[str] = None,
    ) -> tuple[List[Dict[str, Any]], int]:
        """
        Get messages with pagination and filters.
        
        Returns:
            (messages_list, total_count) tuple
        """
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            # Build WHERE clause
            conditions = []
            params = []
            
            if from_msisdn:
                conditions.append("from_msisdn = ?")
                params.append(from_msisdn)
            
            if since:
                conditions.append("ts >= ?")
                params.append(since)
            
            if q:
                conditions.append("LOWER(text) LIKE ?")
                params.append(f"%{q.lower()}%")
            
            where_clause = " AND ".join(conditions) if conditions else "1=1"
            
            # Get total count
            count_query = f"SELECT COUNT(*) FROM messages WHERE {where_clause}"
            cursor.execute(count_query, params)
            total = cursor.fetchone()[0]
            
            # Get paginated results
            query = f"""
                SELECT message_id, from_msisdn, to_msisdn, ts, text
                FROM messages
                WHERE {where_clause}
                ORDER BY ts ASC, message_id ASC
                LIMIT ? OFFSET ?
            """
            params.extend([limit, offset])
            cursor.execute(query, params)
            
            rows = cursor.fetchall()
            messages = [
                {
                    "message_id": row[0],
                    "from": row[1],
                    "to": row[2],
                    "ts": row[3],
                    "text": row[4],
                }
                for row in rows
            ]
            
            return messages, total
        finally:
            conn.close()
    
    @staticmethod
    def get_stats() -> Dict[str, Any]:
        """Get message statistics."""
        conn = get_db_connection()
        cursor = conn.cursor()
        
        try:
            # Total messages
            cursor.execute("SELECT COUNT(*) FROM messages")
            total_messages = cursor.fetchone()[0]
            
            # Unique senders count
            cursor.execute("SELECT COUNT(DISTINCT from_msisdn) FROM messages")
            senders_count = cursor.fetchone()[0]
            
            # Messages per sender (top 10)
            cursor.execute("""
                SELECT from_msisdn, COUNT(*) as count
                FROM messages
                GROUP BY from_msisdn
                ORDER BY count DESC
                LIMIT 10
            """)
            messages_per_sender = [
                {"from": row[0], "count": row[1]}
                for row in cursor.fetchall()
            ]
            
            # First and last message timestamps
            cursor.execute("SELECT MIN(ts), MAX(ts) FROM messages")
            row = cursor.fetchone()
            first_message_ts = row[0] if row[0] else None
            last_message_ts = row[1] if row[1] else None
            
            return {
                "total_messages": total_messages,
                "senders_count": senders_count,
                "messages_per_sender": messages_per_sender,
                "first_message_ts": first_message_ts,
                "last_message_ts": last_message_ts,
            }
        finally:
            conn.close()

